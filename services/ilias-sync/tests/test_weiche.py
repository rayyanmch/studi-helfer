"""Weiche in sync.py (M3): Teil 1 (R23) Moodle-Kurse gehen nie an den ILIAS-Weg; Teil 2a (R25) Moodle-Phase im Lauf
(ohne Test-Moodle hier; gegen das Test-Moodle: tests/test_weiche_moodle.py).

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
        """Gemischte Konfiguration: Moodle-Einträge (gültige und solche, die sich nur als Moodle ausgeben) kommen nie in
        pferd.cfg. Schalter aus (ORDO_MOODLE=0): nur ILIAS im Lauf, wie heute. Schalter an (Feld in config.json oder
        ORDO_MOODLE=1): der gültige Moodle-Kurs läuft in der Moodle-Phase mit (Weiche Teil 2a, R25); ohne Token im
        Schlüsselbund ist er „error“ mit Text, der Lauf „error“ mit `moodleLogin`, nie „login“ (der gilt ILIAS)."""
        for env in ({"ORDO_MOODLE": "0"}, {}, {"ORDO_MOODLE": "1"}):
            with self.subTest(env=env):
                switch_on = env != {"ORDO_MOODLE": "0"}
                ws = self.workspace("weiche-gemischt-" + {"0": "aus", "1": "an"}.get(env.get("ORDO_MOODLE", ""), "feld"))
                ws.config["courses"] += [MOODLE, FAKE_MOODLE, BROKEN_MOODLE]
                ws.config["moodle"] = {"enabled": True, "url": "https://moodle.example.org", "username": "student1",
                                       "login": "password"}
                ws.save_config()
                snap = ws.run(**env)
                run = snap["runs"][0]
                cfg_text = snap["calls"]["pferdCfg"][0]
                for cid in ("mdl-86", "crs-77", "mdl-x"):
                    self.assertNotIn(f"[crawl:{cid}]", cfg_text)
                self.assertEqual(sorted(snap["tree"]), ["Kurs A/Blatt 1.txt",
                                                        "Übung - Analysis - Lineare Algebra/Blatt 1.txt"])
                self.assertFalse(any("Falle" in p for p in snap["tree"]))
                # auch kein leerer Ordner für die Moodle-Einträge (tree zählt nur Dateien)
                self.assertEqual(sorted(p.name for p in ws.target.iterdir()),
                                 ["Kurs A", "Übung - Analysis - Lineare Algebra"])
                self.assertEqual(snap["calls"]["blocked"], {})
                self.assertEqual(snap["calls"]["http"], [])
                self.assertEqual({c: run["courses"][c]["status"] for c in ("crs-101", "grp-202")},
                                 {"crs-101": "done", "grp-202": "done"})
                if not switch_on:
                    self.assertEqual(run["status"], "ok", snap)
                    self.assertEqual(sorted(run["courses"]), ["crs-101", "grp-202"])
                    self.assertNotIn("moodleLogin", run)
                    self.assertEqual(run["initialCourses"], ["crs-101", "grp-202"])
                    self.assertNotIn(["get", "Ordo Moodle", "student1@moodle.example.org"], snap["calls"]["keyring"])
                else:
                    self.assertEqual(run["status"], "error", snap)
                    self.assertEqual(sorted(run["courses"]), ["crs-101", "grp-202", "mdl-86"])
                    self.assertEqual(run["courses"]["mdl-86"]["status"], "error")
                    self.assertEqual(run["courses"]["mdl-86"]["problems"],
                                     ["Your Moodle sign-in has expired. Please sign in again."])
                    self.assertIs(run["moodleLogin"], True)
                    self.assertIn(["get", "Ordo Moodle", "student1@moodle.example.org"], snap["calls"]["keyring"])
                    self.assertEqual(run["initialCourses"], ["crs-101", "grp-202", "mdl-86"])

    def test_nur_moodle_nie_ilias(self) -> None:
        """Nur Moodle-Kurse gewählt. Schalter aus: kein Lauf („Pick at least one course“), nichts angefasst. Schalter an:
        der Lauf startet auch ohne ILIAS-Kennung, der ILIAS-Weg aber gar nicht (keine ILIAS-Anmeldung, kein Schlüssel
        „Studi-Helfer ILIAS“, keine pferd.cfg, kein PFERD); ohne Moodle-Konto: „error“ mit `moodleLogin`."""
        for env in ({"ORDO_MOODLE": "0"}, {"ORDO_MOODLE": "1"}):
            with self.subTest(env=env):
                ws = self.workspace("weiche-nur-moodle-" + env["ORDO_MOODLE"])
                for c in ws.config["courses"]:
                    c["selected"] = False
                ws.config["courses"] += [MOODLE, FAKE_MOODLE]
                if env["ORDO_MOODLE"] == "1":
                    del ws.config["username"]  # nur Moodle: kein ILIAS-Konto nötig
                ws.save_config()
                snap = ws.run(**env)
                self.assertEqual((snap["calls"]["ilias.login"], snap["calls"]["pferdCfg"]), ([], []))
                self.assertFalse([k for k in snap["calls"]["keyring"] if k[1] == "Studi-Helfer ILIAS"])
                self.assertNotIn("pferd.cfg", snap["dataFiles"])
                self.assertEqual(snap["tree"], {})
                if env["ORDO_MOODLE"] == "0":
                    self.assertEqual(snap["rc"], 1)
                    self.assertEqual(snap["stdout"], [{"type": "error", "code": "not_configured",
                                                       "message": "Pick at least one course first."}])
                    self.assertEqual((snap["runs"], snap["calls"]["keyring"]), ([], []))
                else:
                    run = snap["runs"][0]
                    self.assertEqual((snap["rc"], run["status"], run["moodleLogin"], run["exit"]), (0, "error", True, 0))
                    self.assertEqual(sorted(run["courses"]), ["mdl-86"])
                    self.assertFalse(any("<PFERD>" in line for line in snap["log"]))  # PFERD lief nicht
                    self.assertEqual(snap["calls"]["wait_for_network"], [])  # kein Netz-Check für ILIAS


DEAD_PORT_URL = "http://localhost:8399"  # dort antwortet nichts: „Moodle nicht erreichbar“ ohne Test-Moodle


def free_port_check(test: unittest.TestCase) -> None:
    import socket

    try:
        socket.create_connection(("localhost", 8399), timeout=1).close()
    except OSError:
        return
    test.fail("auf localhost:8399 antwortet etwas; der Test braucht dort einen toten Port")


class MoodleWartenTest(unittest.TestCase):
    """Warten aufs Netz vor einem reinen Moodle-Lauf (R35, Prüfer R35): Ziel aus dem Konto (Standard-Port, Proxy wie im
    Moodle-Client) und Abbrechen mitten im Warten auf dem Mac (SIGTERM) und im selben Prozess (SyncControl)."""

    ACCOUNT = {"username": "student1", "login": "password"}

    def host(self, url: str, proxies: Any = None, **block: Any) -> Any:
        from unittest import mock

        from studi_sync import sync

        cfg = {"moodle": {**self.ACCOUNT, "url": url, **block}}
        if proxies is None:  # ohne Proxy (Umgebung des Gerüsts hat einen toten Proxy, macOS sonst die Systemeinstellung)
            with mock.patch("requests.utils.get_environ_proxies", return_value={}):
                return sync._moodle_host(cfg)
        if isinstance(proxies, BaseException):
            with mock.patch("requests.utils.get_environ_proxies", side_effect=proxies):
                return sync._moodle_host(cfg)
        with mock.patch("requests.utils.get_environ_proxies", return_value=proxies):
            return sync._moodle_host(cfg)

    def test_ziel_aus_der_adresse(self) -> None:
        self.assertEqual(self.host("https://moodle.example.org"), ("moodle.example.org", 443))  # echte Seiten: https ohne Port
        self.assertEqual(self.host("https://moodle.example.org/lms"), ("moodle.example.org", 443))
        self.assertEqual(self.host("http://localhost"), ("localhost", 80))  # http gibt es nur lokal (moodle_url_ok)
        self.assertEqual(self.host("http://localhost:8360/lms"), ("localhost", 8360))
        self.assertEqual(self.host("https://moodle.example.org:8443/lms"), ("moodle.example.org", 8443))
        self.assertEqual(self.host("https://10.0.0.5"), ("10.0.0.5", 443))

    def test_ohne_gueltiges_konto_kein_ziel(self) -> None:
        self.assertIsNone(self.host("https://moodle.example.org/login/index.php"))  # keine speicherbare Adresse
        self.assertIsNone(self.host("ftp://moodle.example.org"))
        self.assertIsNone(self.host("http://moodle.example.org"))  # http nur lokal
        self.assertIsNone(self.host("https://moodle.example.org", login=None))  # abgemeldet (wie nach moodleLogout)
        from studi_sync import sync

        self.assertIsNone(sync._moodle_host({}))
        self.assertIsNone(sync._moodle_host({"moodle": "kaputt"}))

    def test_ueber_den_proxy(self) -> None:
        """Wie requests (trust_env): Proxy der Umgebung bzw. des Systems ist das Ziel, NO_PROXY gilt."""
        from studi_sync import sync

        cfg = {"moodle": {**self.ACCOUNT, "url": "https://moodle.example.org"}}
        self.assertEqual(sync._moodle_host(cfg), ("127.0.0.1", 9))  # toter Proxy des Testgerüsts (HTTPS_PROXY)
        local = {"moodle": {**self.ACCOUNT, "url": "http://localhost:8399"}}
        self.assertEqual(sync._moodle_host(local), ("localhost", 8399))  # NO_PROXY=localhost: direkt
        self.assertEqual(self.host("https://moodle.example.org", {"https": "proxy.uni.example:3128"}),
                         ("proxy.uni.example", 3128))  # Proxy ohne Schema
        self.assertEqual(self.host("https://moodle.example.org", {"all": "http://proxy.uni.example"}),
                         ("proxy.uni.example", 80))
        self.assertEqual(self.host("https://moodle.example.org", ValueError("kaputt")), ("moodle.example.org", 443))

    def test_proxy_fehler_ohne_adresse_im_protokoll(self) -> None:
        """Kann requests die Proxy-Einstellungen nicht lesen, geht es direkt weiter; ins Protokoll kommt nur die Art des
        Fehlers, nie dessen Text (darin könnte eine Proxy-Adresse mit Zugangsdaten stehen; Skeptiker R36)."""
        import contextlib
        import io

        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            got = self.host("https://moodle.example.org", ValueError("http://nutzer:geheim@proxy.uni.example:3128"))
        self.assertEqual(got, ("moodle.example.org", 443))
        self.assertIn("[moodle-proxy] RuntimeError: ValueError", err.getvalue())
        self.assertNotIn("geheim", err.getvalue())
        self.assertNotIn("proxy.uni.example", err.getvalue())

    def test_abbruch_im_warten_auf_dem_mac(self) -> None:
        """SIGTERM (Stop in der App) mitten im Warten: Lauf endet gleich als `cancelled` mit Eintrag, ohne Traceback."""
        import os
        import signal
        import time

        free_port_check(self)
        ws = Workspace("moodle-warten-abbruch")
        for c in ws.config["courses"]:
            c["selected"] = False
        ws.config["courses"].append(MOODLE)
        ws.config["moodle"] = {"enabled": True, "url": DEAD_PORT_URL, **self.ACCOUNT}
        ws.save_config()
        proc = ws.start("--auto")
        log = ws.data / "logs" / "current.log"
        t0 = time.time()
        while time.time() - t0 < 30 and not (log.exists() and "Moodle nicht erreichbar" in log.read_text()):
            time.sleep(0.05)
        pid = ws.state().get("pid")
        self.assertIsInstance(pid, int, ws.state())
        os.kill(pid, signal.SIGTERM)
        t1 = time.time()
        out, err = proc.communicate(timeout=60)
        self.assertLess(time.time() - t1, 10)  # nicht erst nach 300 s
        snap = ws.snapshot(proc.returncode, out, err)
        self.assertNotIn("stderr", snap)
        run = snap["runs"][0]
        self.assertEqual((run["status"], run["courses"]["mdl-86"]["status"]), ("cancelled", "cancelled"))
        self.assertEqual(snap["state"].get("lastStatus"), "cancelled")

    def test_abbruch_im_warten_im_selben_prozess(self) -> None:
        """iPad: SyncControl.cancel() beendet das Warten sofort (Schlafen über run.sleep, nicht time.sleep)."""
        import threading
        import time

        from studi_sync import sync
        from studi_sync.common import CONFIG, RUNS, STATE

        free_port_check(self)
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        for f in (RUNS, STATE):
            self.addCleanup(f.unlink, missing_ok=True)
        cfg = {k: v for k, v in json.loads(saved).items() if k != "username"}
        cfg.update(targetDir=str(tests.TEST_ROOT / "moodle-warten-ipad" / "Uni"), courses=[MOODLE],
                   moodle={"enabled": True, "url": DEAD_PORT_URL, **self.ACCOUNT})
        CONFIG.write_text(json.dumps(cfg))
        control = sync.SyncControl()
        result: dict[str, Any] = {}
        thread = threading.Thread(target=lambda: result.update(record=sync.sync(True, control)))
        t0 = time.time()
        thread.start()
        time.sleep(1.0)  # ein Verbindungsversuch zum toten Port, dann im Warten
        control.cancel()
        thread.join(40)
        self.assertLess(time.time() - t0, 6)  # mit time.sleep erst nach Ablauf der 20 s
        record = result["record"]
        self.assertEqual((record["status"], record["courses"]["mdl-86"]["status"]), ("cancelled", "cancelled"))


class StatusKombinationTest(unittest.TestCase):
    """Gesamtstatus aus ILIAS und Moodle (Prüfer R25): offline nur, wenn jede Quelle offline war; eine Quelle offline →
    error mit Kursen, die einen Text haben (sonst zeigt die App nichts); nie „login“ wegen Moodle."""

    def workspace(self, name: str, ilias: bool) -> tuple[Workspace, dict[str, str]]:
        free_port_check(self)
        ws = Workspace(name)
        ws.put("101/Blatt 1.txt", "A\n", mtime=1_790_000_100)
        ws.put("202/Blatt 1.txt", "B\n", mtime=1_790_000_200)
        if not ilias:
            for c in ws.config["courses"]:
                c["selected"] = False
        ws.config["courses"].append(MOODLE)
        ws.config["moodle"] = {"enabled": True, "url": DEAD_PORT_URL, "username": "student1", "login": "password"}
        ws.save_config()
        secret = ws.root / "moodle-secret.json"
        secret.write_text(json.dumps({"token": "0" * 32}))
        return ws, {"GOLDEN_MOODLE_SECRET_FILE": str(secret)}

    def test_nur_moodle_offline(self) -> None:
        """Nur Moodle, Moodle nicht erreichbar, das Internet geht: offline, aber `iliasDown` nur mit ILIAS-Kursen
        (sonst sagte die App „ILIAS isn't responding“, obwohl gar kein ILIAS dabei ist)."""
        ws, env = self.workspace("status-nur-moodle-offline", ilias=False)
        snap = ws.run(GOLDEN_INTERNET="1", GOLDEN_FAST_CLOCK="1", **env)
        run = snap["runs"][0]
        self.assertEqual((run["status"], run["iliasDown"], run["moodleLogin"]), ("offline", False, False))
        self.assertEqual(snap["calls"]["internet_ok"], 0)

    def test_nur_moodle_wartet_aufs_netz(self) -> None:
        """Nur Moodle: vor dem Abruf auf die Moodle-Seite warten wie sonst auf ILIAS (Aufwachen ohne Netz, R35);
        automatisch bis zu 300 s, von Hand 20 s; ILIAS wird dabei nicht gefragt, die Adresse steht nicht im Protokoll."""
        for args, seconds in ((("--auto",), 300), ((), 20)):
            with self.subTest(args=args):
                ws, env = self.workspace(f"status-nur-moodle-warten{len(args)}", ilias=False)
                snap = ws.run(*args, GOLDEN_FAST_CLOCK="1", **env)
                run = snap["runs"][0]
                self.assertEqual(run["status"], "offline")
                self.assertIn(f"Moodle nicht erreichbar, warte bis zu {seconds} s auf Netzwerk …", snap["log"])
                self.assertIn("Moodle nach dem Warten nicht erreichbar", snap["log"])
                self.assertEqual(snap["calls"]["wait_for_network"], [])
                # gewartet = Zeit bis zur Frist in 5-s-Schritten (Uhr stellt nur vor); keine 10-min-Wiederholung
                self.assertGreaterEqual(snap["calls"]["slept"]["seconds"], seconds)
                self.assertLess(snap["calls"]["slept"]["seconds"], seconds + 10)
                self.assertFalse([line for line in snap["log"] if "8399" in line or "localhost" in line], snap["log"])

    def test_ilias_ok_moodle_offline(self) -> None:
        ws, env = self.workspace("status-moodle-offline", ilias=True)
        snap = ws.run(**env)
        run = snap["runs"][0]
        self.assertEqual((run["status"], run["moodleLogin"]), ("error", False), snap)
        # mit ILIAS-Kursen hat der ILIAS-Teil gewartet: kein zweites Warten auf Moodle
        self.assertFalse([line for line in snap["log"] if line.startswith("Moodle nicht erreichbar")], snap["log"])
        self.assertEqual({c: run["courses"][c]["status"] for c in run["courses"]},
                         {"crs-101": "done", "grp-202": "done", "mdl-86": "error"})
        self.assertTrue(run["courses"]["mdl-86"]["problems"])

    def test_ilias_offline_moodle_offline(self) -> None:
        for internet, down in (("0", False), ("1", True)):
            with self.subTest(internet=internet):
                ws, env = self.workspace(f"status-beide-offline-{internet}", ilias=True)
                extra = {"GOLDEN_OFFLINE": "1", "GOLDEN_FAST_CLOCK": "1"}
                if internet == "1":
                    extra["GOLDEN_INTERNET"] = "1"
                run = ws.run(**env, **extra)["runs"][0]
                self.assertEqual((run["status"], run["iliasDown"]), ("offline", down))

    def test_moodle_problemtext_ist_kein_ilias_anmeldefehler(self) -> None:
        """Moodle-Problemtexte enthalten Dateinamen; „Login failed“ darin macht den Lauf nicht zu „login“ (die Regel
        AUTH_ERRORS gilt nur für ILIAS-Probleme, Skeptiker R27)."""
        ws, env = self.workspace("status-moodle-text", ilias=True)
        run = ws.run(GOLDEN_MOODLE_FAKE="problem:Moodle: Login failed.pdf has the wrong size", **env)["runs"][0]
        self.assertEqual((run["status"], run["courses"]["crs-101"]["status"]), ("error", "done"))

    def test_moodle_phase_scheitert_mit_ausnahme(self) -> None:
        """Unerwartete Ausnahme in der Moodle-Phase: der Lauf endet trotzdem mit Eintrag, Moodle-Kurse „error“ mit Text."""
        ws, env = self.workspace("status-moodle-ausnahme", ilias=True)
        snap = ws.run(GOLDEN_MOODLE_FAKE="raise", **env)
        run = snap["runs"][0]
        self.assertEqual((snap["rc"], run["status"]), (0, "error"))
        self.assertNotIn("stderr", snap)
        self.assertEqual(run["courses"]["mdl-86"]["problems"], ["Moodle: couldn't update this course"])
        self.assertIn({"course": None, "message": "Moodle: couldn't update your courses"}, run["problems"])
        self.assertEqual(run["courses"]["crs-101"]["status"], "done")

    def test_fataler_fehler_alle_moodle_kurse_mit_text(self) -> None:
        """Moodle nicht erreichbar schon im ersten Kurs: die übrigen Kurse bekommen keinen Versuch, aber denselben Text
        (sonst zeigte die App für sie nichts, Skeptiker R27)."""
        ws, env = self.workspace("status-fatal", ilias=True)
        ws.config["courses"].append({"id": "mdl-87", "source": "moodle", "kind": "crs", "refId": "87",
                                     "title": "Statistik", "folder": "Statistik", "selected": True})
        ws.save_config()
        run = ws.run(**env)["runs"][0]
        for cid in ("mdl-86", "mdl-87"):
            with self.subTest(cid=cid):
                self.assertEqual(run["courses"][cid]["status"], "error")
                self.assertTrue(run["courses"][cid]["problems"], run["courses"][cid])

    def test_moodle_eintrag_ohne_titel_bricht_ilias_nicht_ab(self) -> None:
        ws, env = self.workspace("status-ohne-titel", ilias=True)
        ws.config["courses"][-1] = {"id": "mdl-86", "refId": "86", "source": "moodle", "selected": True}
        ws.save_config()
        snap = ws.run(**env)
        run = snap["runs"][0]
        self.assertNotIn("stderr", snap)
        self.assertEqual(snap["rc"], 0)
        self.assertEqual((run["courses"]["crs-101"]["status"], run["courses"]["mdl-86"]["status"]), ("done", "error"))
        self.assertEqual(run["courses"]["mdl-86"]["title"], "mdl-86")
        self.assertIn("Kurs A/Blatt 1.txt", snap["tree"])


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
    """appapi/session.py _precheck (iPad: startSync antwortet sofort) prüft wie sync.sync(): Schalter aus und nur
    Moodle-Kurse → gleich „Pick at least one course first“ (Prüfer R23); Schalter an → nur Moodle geht, auch ohne
    ILIAS-Kennung, mit ILIAS-Kursen aber nicht ohne (Prüfer R25)."""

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
        # Schalter an (Weiche Teil 2a): nur Moodle gewählt geht, auch ohne ILIAS-Kennung
        no_user = {k: v for k, v in base.items() if k != "username"}
        CONFIG.write_text(json.dumps({**no_user, "courses": [MOODLE], "moodle": {"enabled": True}}))
        self.assertIsNone(session._precheck())
        CONFIG.write_text(json.dumps({**no_user, "courses": [MOODLE, lenient], "moodle": {"enabled": True}}))
        self.assertEqual(session._precheck(), session._fail("not_logged_in", "You are not signed in. Please sign in again."))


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

import tests  # noqa: F401  Gerüst zuerst: eigener Datenordner, kein ORDO_MOODLE (test_harness verlangt das)

"""Lücken aus dem Test der Tests R36 (Runden 34 und 35: Warten auf die Moodle-Seite vor einem reinen Moodle-Lauf, Ziel
aus Konto und Proxy, Mitteilungen mit Moodle, Morgen-Mitteilung, Blatt-Fristen aus Moodle-Aufgaben, Schalter in
getDeadlines, Einrichtung). Jeder Test hier findet einen eingebauten Fehler, den die bisherigen Tests nicht bemerkten;
die Fristen-Fälle laufen in Python (iPad) und Node (Mac)."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import threading
import unittest
from datetime import datetime
from typing import Any
from unittest import mock

import tests.test_auswertungen_r31 as r31
import tests.test_weiche as weiche
from studi_sync.common import CONFIG

NODE = shutil.which("node")


def write(path: Any, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data))


class WartenR36Test(unittest.TestCase):
    """sync.wait_for_network ohne Netz (Verbindungen nachgestellt)."""

    def test_ilias_auf_port_443(self) -> None:
        """Fehler „wait_for_network fragt Port 80“: ILIAS wird über HTTPS (443) geprüft; der Golden-Test lässt das echte
        wait_for_network nur gegen die Netzsperre laufen, die jeden Port gleich sperrt."""
        from studi_sync import sync
        from studi_sync.common import ILIAS_HOST

        seen: list[Any] = []
        with mock.patch.object(sync.socket, "create_connection",
                               lambda address, timeout=0: seen.append(address) or mock.Mock()):
            self.assertTrue(sync.wait_for_network(20, lambda _line: None))
        self.assertEqual(seen, [(ILIAS_HOST, 443)])


class MoodleZielR36Test(weiche.MoodleWartenTest):
    """_moodle_host: Proxy-Angaben, die requests anders liest als eine Adresse mit Schema und Port."""

    test_ziel_aus_der_adresse = test_ohne_gueltiges_konto_kein_ziel = test_ueber_den_proxy = None  # type: ignore[assignment]
    test_abbruch_im_warten_auf_dem_mac = test_abbruch_im_warten_im_selben_prozess = None  # type: ignore[assignment]
    test_proxy_fehler_ohne_adresse_im_protokoll = None  # type: ignore[assignment]  # steht schon in test_weiche

    def test_proxy_ohne_schema_und_port(self) -> None:
        """Fehler „Proxy ohne Schema als https“: requests nimmt dafür http (Port 80), nicht https (443)."""
        self.assertEqual(self.host("https://moodle.example.org", {"https": "proxy.uni.example"}), ("proxy.uni.example", 80))

    def test_proxy_mit_ungueltigem_port(self) -> None:
        """Fehler „ungültiger Port → Standard-Port“: Proxy mit Port 99999 ist kein Ziel (nicht raten)."""
        self.assertIsNone(self.host("https://moodle.example.org", {"https": "http://proxy.uni.example:99999"}))

    def test_proxy_ohne_host(self) -> None:
        """Fehler „Host-Prüfung fehlt“: „http://:3128“ hat keinen Host; sonst würde auf (None, 3128) gewartet, also
        auf einen Dienst des eigenen Rechners."""
        self.assertIsNone(self.host("https://moodle.example.org", {"https": "http://:3128"}))

    # echter Fehler (R36, behoben in R36): kaputte Proxy-Adresse ließ den reinen Moodle-Lauf ohne Eintrag abstürzen
    def test_kaputte_proxy_adresse_kein_absturz(self) -> None:
        """Echter Fehler: Proxy „http://[::1“ (Klammer fehlt, z. B. HTTPS_PROXY von Hand) → urlsplit wirft ValueError
        außerhalb des try in _moodle_host, und _sync_logged ruft _moodle_host ohne try auf: Der reine Moodle-Lauf endet
        mit „internal“, ohne Eintrag in runs.jsonl, state.json bleibt „running“ (vor R35 meldete die Moodle-Phase das
        als Fehler mit Eintrag). Erwartet: kein Ziel oder direkt wie ohne Proxy."""
        self.assertIn(self.host("https://moodle.example.org", {"https": "http://[::1"}), (None, ("moodle.example.org", 443)))

    # echter Fehler (R36, behoben in R36): ein Abbruch während der Proxy-Abfrage wurde verschluckt
    def test_abbruch_in_der_proxy_abfrage_geht_durch(self) -> None:
        """Echter Fehler (Mac): Ein SIGTERM (Stop in der App) während `import requests.utils` oder der Proxy-Abfrage wirft
        Cancelled innerhalb von `try … except Exception` in _moodle_host; der Abbruch wird verschluckt, es geht direkt
        weiter, und wait_for_host fragt run.cancelled nicht: Der Stop wirkt erst nach bis zu 300 s (automatisch) bzw.
        20 s. Dass _moodle_host im Arbeitsstand nach 0d97dda im äußeren try steht, hilft nicht (das innere except fängt
        zuerst). Nachgestellt: get_environ_proxies wirft Cancelled. Wird es anders behoben (z. B. run.cancelled im Warten
        prüfen), diesen Test anpassen."""
        from studi_sync import sync

        with self.assertRaises(sync.Cancelled):
            self.host("https://moodle.example.org", sync.Cancelled())


class InProzessWartenR36Test(unittest.TestCase):
    def test_ipad_wartet_hoechstens_20_s(self) -> None:
        """Fehler „net_wait = 300 if auto“: Im selben Prozess (iPad, Hintergrund-Abruf) wartet auch ein automatischer
        Lauf nur 20 s auf die Moodle-Seite (Hintergrundzeit ist knapp); der Test vor Moodle bricht nach 1 s ab und
        bemerkt die Wartezeit deshalb nicht. Warten nachgestellt, danach abgebrochen (nichts im Datenordner)."""
        from studi_sync import sync
        from studi_sync.common import RUNS, STATE

        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        for f in (RUNS, STATE):
            self.addCleanup(f.unlink, missing_ok=True)
        cfg = {k: v for k, v in json.loads(saved).items() if k != "username"}
        cfg.update(targetDir=str(tests.TEST_ROOT / "r36-ipad-warten" / "Uni"), courses=[weiche.MOODLE],
                   moodle={"enabled": True, "url": weiche.DEAD_PORT_URL, "username": "student1", "login": "password"})
        CONFIG.write_text(json.dumps(cfg))
        waited: list[Any] = []

        def fake_wait(host: str, port: int, timeout_s: int, log: Any, sleep: Any = None, label: str = "") -> bool:
            waited.append((host, port, timeout_s, label))
            control.cancel()  # danach nichts mehr (keine Moodle-Phase, keine Auswertungen im Datenordner)
            return False

        for auto in (True, False):
            with self.subTest(auto=auto), mock.patch.object(sync, "wait_for_host", fake_wait):
                waited.clear()
                control = sync.SyncControl()
                result: dict[str, Any] = {}
                thread = threading.Thread(target=lambda: result.update(record=sync.sync(auto, control)))
                thread.start()
                thread.join(60)
                self.assertEqual(result["record"]["status"], "cancelled")
                self.assertEqual(waited, [("localhost", 8399, 20, "Moodle")])


class DigestR36Test(r31.FristenTest):
    """sync.deadline_digest mit Moodle (Schalter an), Fälle neben R32/R33."""

    test_python = test_node_gleich = test_ohne_moodle_stand_bleibt_alles = test_nfd_pfad = None  # type: ignore[assignment]

    def digest(self, month: int, day: int, hour: int = 8) -> Any:
        from studi_sync import sync

        (self.data / "reminders-sent.json").unlink(missing_ok=True)
        return sync.deadline_digest(datetime(2026, month, day, hour, 0))

    def blatt5(self) -> str:
        return str(self.target / "AlgoDat" / "16. November - 22. November/Blatt05.pdf")

    def test_blatt_frist_ohne_titel_zaehlt_nicht_fuer_die_kopie(self) -> None:
        """Fehler „Blatt-Liste ohne Titel-Prüfung“: Eine Blatt-Frist ohne Titel (kaputte Datei) aus der Aufgaben-Datei
        zählt für die Wahl der Kopie nicht, wie in getDeadlines (`_usable`); sonst fiele sie statt der echten Kopie weg."""
        self.prepare()
        sheets_data = json.loads((self.data / "sheet-deadlines.json").read_text())
        sheets_data["deadlines"].insert(0, {**r31.sheet_deadline(self.blatt5(), "x", "2026-12-23"), "title": None,
                                            "kind": "abgabe"})
        write(self.data / "sheet-deadlines.json", sheets_data)
        self.assertEqual(self.digest(12, 20), "Due tomorrow: Submit Blatt05, by 10:00")  # nur ILIAS (crs-1)

    def test_moodle_eintrag_ohne_titel_zaehlt_nicht(self) -> None:
        """Fehler „Moodle-Liste ohne Titel-Prüfung“: Ein Moodle-Eintrag ohne Titel zur selben Aufgabe (früher in der
        Liste, anderes Datum) bestimmt nicht das Datum der Aufgabe, wie in getDeadlines."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        broken = {**r31.moodle_deadline(850, "Übungsblatt 5", "2026-12-08"), "title": None, "kind": "klausur"}
        moodle["deadlines"].insert(0, broken)
        write(self.data / "moodle-deadlines.json", moodle)
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(self.blatt5(), "Submit Zwischenbericht", "2026-12-08"),
            r31.sheet_deadline(self.blatt5(), "Submit Blatt05", "2026-12-21")]})
        from studi_sync.appapi import deadlines as app

        sheets = sorted((d["title"], d["date"]) for d in app.get_deadlines()["deadlines"]
                        if d.get("category") == "sheet" and d["courseId"] == "mdl-98")
        self.assertEqual(sheets, [("Submit Zwischenbericht", "2026-12-08")])
        self.assertEqual(self.digest(12, 7), "2 deadlines today and tomorrow: Übungsblatt 3, Submit Zwischenbericht")

    def test_sechs_bis_einundzwanzig_uhr(self) -> None:
        """Fehler „erst ab 7 Uhr“: Die Morgen-Mitteilung gilt von 6:00 bis 20:59."""
        self.prepare()
        self.assertEqual(self.digest(12, 20, hour=6), "Due tomorrow: Submit Blatt05, by 10:00")
        self.assertEqual(self.digest(12, 20, hour=20), "Due tomorrow: Submit Blatt05, by 10:00")
        self.assertIsNone(self.digest(12, 20, hour=5))
        self.assertIsNone(self.digest(12, 20, hour=21))

    def test_nur_submitted_true_ist_abgegeben(self) -> None:
        """Fehler „submitted wahr statt true“: Nur `submitted: true` ist in Moodle abgegeben (wie getDeadlines)."""
        self.prepare()
        for value in ("yes", 1, "false"):
            with self.subTest(submitted=value):
                moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
                for d in moodle["deadlines"]:
                    d["submitted"] = value
                write(self.data / "moodle-deadlines.json", moodle)
                self.assertEqual(self.digest(12, 6), "Due tomorrow: Übungsblatt 3, by 10:00")

    def test_nicht_objekte_lassen_kopien_nicht_durch(self) -> None:
        """Fehler „Nicht-Objekte in der Moodle-Liste“: Eine Zahl oder null in der Liste lässt die Wahl der Blatt-Kopie
        nicht scheitern (sonst meldete sich die Kopie der verlängerten Aufgabe am 21.12. doch)."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        moodle["deadlines"][:0] = [5, None]
        write(self.data / "moodle-deadlines.json", moodle)
        self.assertEqual(self.digest(12, 20), "Due tomorrow: Submit Blatt05, by 10:00")

    def test_schalter_aus_der_umgebung(self) -> None:
        """Fehler „ORDO_MOODLE ignoriert“: Die Morgen-Mitteilung folgt dem Schalter wie der Abruf und getDeadlines,
        auch wenn er aus der Umgebung kommt."""
        self.prepare()
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "moodle": {**cfg["moodle"], "enabled": False}}))
        with mock.patch.dict(os.environ, {"ORDO_MOODLE": "1"}):
            self.assertEqual(self.digest(12, 22), "Due tomorrow: Übungsblatt 5, by 12:00")
        CONFIG.write_text(json.dumps(cfg))
        with mock.patch.dict(os.environ, {"ORDO_MOODLE": "0"}):
            self.assertIsNone(self.digest(12, 22))

    def test_zwei_moodle_abgaben_am_selben_tag(self) -> None:
        """Fehler „gleicher Kurs und Tag nur einmal“: Zwei Moodle-Aufgaben desselben Kurses am selben Tag melden sich
        beide; nur Blatt-Fristen weichen einer Abgabe am selben Tag."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        moodle["deadlines"].append(r31.moodle_deadline(851, "Übungsblatt 6", "2026-12-23"))
        write(self.data / "moodle-deadlines.json", moodle)
        self.assertEqual(self.digest(12, 22), "2 deadlines tomorrow: Übungsblatt 5, Übungsblatt 6")

    # echter Fehler (R36, behoben in R36): Moodle-Eintrag mit Titel null erschien als „None“
    def test_eintrag_ohne_titel_nicht_als_none(self) -> None:
        """Echter Fehler: Ein Eintrag ohne Titel (kaputte moodle-deadlines.json, `"title": null`) fehlt in getDeadlines
        (`_usable`), die Morgen-Mitteilung meldete ihn aber als „Due tomorrow: None, by 12:00“. Behoben: deadline_digest
        nimmt wie getDeadlines nur Einträge mit Titel als Text."""
        self.prepare()
        write(self.data / "sheet-deadlines.json", {"deadlines": []})
        bad = {**r31.moodle_deadline(851, "x", "2026-12-08"), "title": None}
        write(self.data / "moodle-deadlines.json", {"updatedAt": 1, "deadlines": [bad]})
        from studi_sync.appapi import deadlines as app

        self.assertFalse([d for d in app.get_deadlines()["deadlines"] if d.get("source") == "Moodle"])
        self.assertIsNone(self.digest(12, 7))


class FristenR36Test(r31.FristenTest):
    """getDeadlines auf Mac (backend.js) und iPad (appapi/deadlines.py): Fälle neben R31/R33."""

    test_python = test_node_gleich = test_ohne_moodle_stand_bleibt_alles = test_nfd_pfad = None  # type: ignore[assignment]

    def both(self) -> list[dict[str, Any]]:
        py = self.python()
        if NODE:
            self.assertEqual(self.node(), json.loads(json.dumps(py)))
        return py

    def full(self) -> tuple[Any, Any]:
        """(Python, Node) der ganzen Antwort (mit updatedAt)."""
        from studi_sync.appapi import deadlines as app

        py = json.loads(json.dumps(app.get_deadlines()))
        if not NODE:
            return py, py
        script = "process.stdout.write(JSON.stringify(require(process.argv[1]).getDeadlines()))"
        r = subprocess.run(["node", "-e", script, str(r31.REPO / "desktop/lib/backend.js")], capture_output=True,
                           text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        return py, json.loads(r.stdout)

    def sheets_of(self, entries: list[dict[str, Any]], course: str = "mdl-98") -> list[tuple[str, str]]:
        return sorted((d["title"], d["date"]) for d in entries if d.get("category") == "sheet" and d["courseId"] == course)

    def blatt5(self) -> str:
        return str(self.target / "AlgoDat" / "16. November - 22. November/Blatt05.pdf")

    def test_erste_frist_je_aufgabe_gilt(self) -> None:
        """Fehler „letzte Frist je Aufgabe gewinnt“: Stehen zwei Moodle-Fristen derselben Aufgabe in der Datei, gilt die
        erste (wie die Doppel-Regel in moodle/deadlines.py) für die Wahl der Blatt-Kopie."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        moodle["deadlines"].append(r31.moodle_deadline(850, "Übungsblatt 5 (alt)", "2026-12-09"))  # kein Blatt-Tag
        write(self.data / "moodle-deadlines.json", moodle)
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(self.blatt5(), "Submit Zwischenbericht", "2026-12-08"),
            r31.sheet_deadline(self.blatt5(), "Submit Blatt05", "2026-12-21")]})
        self.assertEqual(self.sheets_of(self.both()), [("Submit Zwischenbericht", "2026-12-08")])

    def test_ohne_zielordner_kein_absturz(self) -> None:
        """Fehler „ohne targetDir-Prüfung“: Ohne Zielordner (targetDir null) rechnet der Mac weiter (vorher TypeError in
        path.join, die Übersicht bliebe leer); nichts fällt weg, weil Ordo die Dateien nicht finden kann."""
        self.prepare()
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "targetDir": None}))
        self.assertIn(("Submit Blatt05", "2026-12-21"), self.sheets_of(self.both()))

    def test_ungueltiges_datum_einer_blatt_frist(self) -> None:
        """Fehler „Abstand bei ungültigem Datum = 0“: Eine Blatt-Frist mit unlesbarem Datum aus der Aufgaben-Datei ist
        unendlich weit weg; es fällt die echte Kopie weg, nicht sie."""
        self.prepare()
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(self.blatt5(), "Submit Kaputt", "bald"),
            r31.sheet_deadline(self.blatt5(), "Submit Blatt05", "2026-12-21")]})
        self.assertEqual(self.sheets_of(self.both()), [("Submit Kaputt", "bald")])

    def test_unendlicher_stand_zaehlt_nicht(self) -> None:
        """Fehler „updatedAt Infinity zählt“: `1e999` in moodle-deadlines.json (JSON.parse → Infinity) ist kein Stand;
        es gilt der ILIAS-Stand, auf Mac und iPad gleich."""
        self.prepare()
        write(self.data / "deadlines.json", {"updatedAt": 1000, "deadlines": []})
        text = (self.data / "moodle-deadlines.json").read_text().replace('"updatedAt": 1', '"updatedAt": 1e999', 1)
        (self.data / "moodle-deadlines.json").write_text(text)
        py, node = self.full()
        self.assertEqual((py["updatedAt"], node["updatedAt"]), (1_000_000, 1_000_000))

    def test_stand_true_zaehlt_nicht(self) -> None:
        """Fehler „updatedAt true zählt als 1“: Ein Wahrheitswert ist kein Stand (Node: typeof boolean)."""
        self.prepare()
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        write(self.data / "moodle-deadlines.json", {**moodle, "updatedAt": True})
        py, node = self.full()
        self.assertEqual((py["updatedAt"], node["updatedAt"]), (None, None))

    def test_punkt_im_gemerkten_pfad(self) -> None:
        """Fehler „„.“ erlaubt“: Ein gemerkter Pfad mit „.“-Teil ist ungültig (wie rel_ok in moodle/files.py), auch wenn
        er sich zum echten Blatt auflöst; die Blatt-Frist bleibt dann stehen."""
        self.prepare()
        state = json.loads((self.data / "moodle-state" / "mdl-98.json").read_text())
        state["files"] = [{"cmid": 850, "filepath": "/", "filename": "Blatt05.pdf",
                           "path": "./16. November - 22. November/Blatt05.pdf"}]
        write(self.data / "moodle-state" / "mdl-98.json", state)
        self.assertIn(("Submit Blatt05", "2026-12-21"), self.sheets_of(self.both()))

    def test_gleiches_datum_die_erste(self) -> None:
        """Fehler „bei gleichem Datum die letzte“: Zwei Abgaben am selben Tag aus der Aufgaben-Datei, gleich weit weg:
        die erste in der Liste fällt weg (Mac und iPad gleich)."""
        self.prepare()
        write(self.data / "sheet-deadlines.json", {"updatedAt": 1, "deadlines": [
            r31.sheet_deadline(self.blatt5(), "Submit Erste", "2026-12-21"),
            r31.sheet_deadline(self.blatt5(), "Submit Zweite", "2026-12-21")]})
        self.assertEqual(self.sheets_of(self.both()), [("Submit Zweite", "2026-12-21")])

    def test_schalter_aus_der_umgebung(self) -> None:
        """Fehler „ORDO_MOODLE ignoriert“ in backend.js: getDeadlines folgt dem Schalter auch aus der Umgebung, wie der
        Abruf (courses_of mit os.environ); test_moodle_app prüft das nur für das iPad (Python)."""
        self.prepare()
        cfg = json.loads(CONFIG.read_text())
        CONFIG.write_text(json.dumps({**cfg, "moodle": {**cfg["moodle"], "enabled": False}}))
        with mock.patch.dict(os.environ, {"ORDO_MOODLE": "1"}):
            entries = self.both()
        self.assertTrue([d for d in entries if d.get("source") == "Moodle"])
        CONFIG.write_text(json.dumps(cfg))
        with mock.patch.dict(os.environ, {"ORDO_MOODLE": "0"}):
            entries = self.both()
        self.assertFalse([d for d in entries if d.get("source") == "Moodle"])

    def test_cmid_true_ist_keine_aufgabe(self) -> None:
        """Fehler „cmid true zählt als 1“: `"cmid": true` im Stand ist keine Aktivität 1 (Python: True == 1)."""
        self.prepare()
        state = json.loads((self.data / "moodle-state" / "mdl-98.json").read_text())
        state["files"].append({"cmid": True, "filepath": "/", "filename": "Folien.pdf", "path": "Woche 1/Folien.pdf"})
        write(self.data / "moodle-state" / "mdl-98.json", state)
        moodle = json.loads((self.data / "moodle-deadlines.json").read_text())
        moodle["deadlines"].append(r31.moodle_deadline(1, "Projekt", "2027-01-25"))  # anderer Tag als die Blatt-Frist
        write(self.data / "moodle-deadlines.json", moodle)
        self.assertIn(("Submit Projekt", "2027-01-20"), self.sheets_of(self.both()))


@unittest.skipUnless(NODE, "node fehlt")
class ConfiguredR36Test(unittest.TestCase):
    def test_lockerer_ilias_kurs_zaehlt(self) -> None:
        """Fehler „is_configured: selected nur true“: Wie isConfigured (Mac) und der Abruf zählt ein ILIAS-Kurs mit
        `selected: 1` als gewählt."""
        from studi_sync.appapi import files

        cfg = {"targetDir": "/x", "courses": [{"id": "crs-1", "kind": "crs", "refId": "1", "title": "K", "selected": 1}]}
        script = ("const setup=require(process.argv[1]);"
                  "process.stdout.write(JSON.stringify(setup.isConfigured(JSON.parse(process.argv[2]))))")
        r = subprocess.run(["node", "-e", script, str(r31.REPO / "desktop/lib/setup.js"), json.dumps(cfg)],
                           capture_output=True, text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIs(json.loads(r.stdout), True)
        self.assertIs(files.is_configured(cfg), True)


if __name__ == "__main__":
    unittest.main()

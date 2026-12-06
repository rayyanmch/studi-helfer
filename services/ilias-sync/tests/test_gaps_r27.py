"""Lücken-Tests aus dem Test der Tests in Prüfrunde 27 (Moodle-Phase in sync.py, moodle/run.py, Fristen-Abbruch,
iPad-Vorprüfung, Helfer-Befehle). Jeder Test ist mit dem Original grün und mit dem im Kommentar genannten eingebauten
Fehler rot. Alle laufen ohne Test-Moodle und ohne Netz: Teile, die ILIAS oder Moodle bräuchten, sind ersetzt.
"""

import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

import argparse
import contextlib
import json
import os
import unittest
from typing import Any, Callable, Optional
from unittest import mock

from studi_sync import sync
from studi_sync.common import CONFIG, DATA_DIR, RUNS, STATE, AppError
from tests.test_moodle_deadlines import MANIFEST, RECORDED, FixtureClient
from tests.test_weiche import MOODLE

ILIAS_101 = {"id": "crs-101", "kind": "crs", "refId": "101", "title": "Kurs A", "folder": "Kurs A", "selected": True}
MDL_A = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "Analysis I", "folder": "Analysis",
         "selected": True}
MDL_B = {"id": "mdl-90", "source": "moodle", "kind": "crs", "refId": "90", "title": "Statistik", "folder": "Statistik",
         "selected": True}
ACCOUNT_URL = "https://moodle.example.org"
MOODLE_BLOCK = {"enabled": True, "url": ACCOUNT_URL, "username": "student1", "login": "password"}


def keep_data_dir(test: unittest.TestCase) -> None:
    """Dateien, die ein Lauf im Datenordner des Gerüsts anlegt (runs.jsonl, state.json, Fristen, Logs …), nach dem
    Test wieder entfernen; config.json bleibt, wie sie war."""
    import shutil

    before = {p.name for p in DATA_DIR.iterdir()}
    kept = {f: f.read_bytes() for f in (CONFIG, RUNS, STATE) if f.is_file()}  # vorhandene Dateien unverändert zurück

    def clean() -> None:
        for p in DATA_DIR.iterdir():
            if p.name not in before:
                shutil.rmtree(p) if p.is_dir() else p.unlink()
        for f, content in kept.items():
            f.write_bytes(content)

    test.addCleanup(clean)


def run_in_process(test: unittest.TestCase, courses: list[dict[str, Any]],
                   pferd: Optional[Callable[[Any, Any], int]] = None,
                   moodle_phase: Optional[Callable[..., dict[str, Any]]] = None) -> tuple[dict[str, Any], list[str]]:
    """`sync._sync_logged` im Testprozess (Mac-Weg, ohne Signal-Handler): Netz-Check, PFERD, ILIAS-Anmeldung und die
    Moodle-Phase sind ersetzt. ILIAS-Kursordner enthalten schon eine Datei (kein erster Import, keine „Fristen vorab“)."""
    from studi_sync.moodle import run as mrun

    keep_data_dir(test)
    target = tests.TEST_ROOT / f"r27-{test.id().rsplit('.', 2)[-2]}-{test.id().rsplit('.', 1)[-1]}" / "Uni"
    for c in courses:
        if not str(c["id"]).startswith("mdl-"):
            (target / c["folder"]).mkdir(parents=True, exist_ok=True)
            (target / c["folder"] / "Alt.txt").write_text("alt\n")
    cfg = {"username": "golden-test", "targetDir": str(target), "notifications": False, "randomDelayMin": 0,
           "courses": courses, "moodle": MOODLE_BLOCK}
    run = sync.Run("manual", courses)
    run.state = lambda **extra: None  # type: ignore[method-assign]  – state.json bleibt unberührt
    log: list[str] = []

    def no_ilias(*_a: Any, **_k: Any) -> Any:
        raise AppError("unreachable", "Can't reach ILIAS.")

    def no_pferd(r: Any, _log: Any) -> int:
        for c in courses:
            if c["id"] in r.courses and c["id"] not in r.moodle_ids:
                r.courses[c["id"]]["status"] = "done"
        return 0

    def no_moodle(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise AssertionError("Moodle-Phase unerwartet")

    with mock.patch.object(sync, "wait_for_network", lambda *a, **k: True), \
            mock.patch.object(sync, "wait_for_host", lambda *a, **k: True), \
            mock.patch.object(sync, "run_pferd", pferd or no_pferd), \
            mock.patch("studi_sync.ilias.login", no_ilias), \
            mock.patch.object(mrun, "sync_in_run", moodle_phase or no_moodle):
        record = sync._sync_logged(cfg, courses, False, run, log.append)
    return record, log


class MoodlePhaseImLaufTest(unittest.TestCase):
    """sync._sync_logged rund um die Moodle-Phase (Weiche Teil 2a)."""

    def test_keine_moodle_phase_nach_abbruch_waehrend_pferd(self) -> None:
        """Fehler „Moodle-Phase auch nach Abbruch“ (`if moodle and not run.cancelled` → `if moodle`): Kommt Stop,
        während PFERD die ILIAS-Kurse lädt, darf danach kein Moodle-Zugang mehr geöffnet werden (Schlüsselbund, Netz);
        der Moodle-Kurs ist „cancelled“, nicht „error“. Der Stop-Test gegen das Test-Moodle bricht erst in der
        Moodle-Phase ab, der Golden-Test hat keine Moodle-Kurse."""
        calls: list[Any] = []

        def stop_during_pferd(r: Any, _log: Any) -> int:
            r.cancelled = True  # wie on_term: SIGTERM, während PFERD läuft
            return 0

        def phase(*args: Any, **_k: Any) -> dict[str, Any]:
            calls.append(args)
            return {"login": False, "offline": False}

        record, _log = run_in_process(self, [ILIAS_101, MDL_A], pferd=stop_during_pferd, moodle_phase=phase)
        self.assertEqual(calls, [])
        self.assertEqual(record["status"], "cancelled")
        self.assertEqual({c: record["courses"][c]["status"] for c in record["courses"]},
                         {"crs-101": "cancelled", "mdl-86": "cancelled"})

    def test_ausnahme_in_der_phase_laesst_fertige_kurse_fertig(self) -> None:
        """Fehler „Ausnahme in der Moodle-Phase: alle Moodle-Kurse error“ (Bedingung `status in (running, waiting)`
        weggelassen): Scheitert die Phase nach dem ersten fertigen Kurs (z. B. volle Platte beim Fristen-Schreiben,
        Import-Fehler), bleibt der fertige Kurs „done“ ohne Problem; nur der unfertige bekommt den Text."""
        def phase(r: Any, _cfg: Any, courses: list[dict[str, Any]], _target: Any, _log: Any) -> dict[str, Any]:
            a, b = courses[0]["id"], courses[1]["id"]
            r.start_course(a)
            r.courses[a]["status"] = "done"
            r.finish_course(a)
            r.start_course(b)
            raise RuntimeError("kaputt")

        record, log = run_in_process(self, [MDL_A, MDL_B], moodle_phase=phase)
        self.assertEqual(record["status"], "error")
        self.assertEqual((record["courses"]["mdl-86"]["status"], record["courses"]["mdl-86"]["problems"]), ("done", []))
        self.assertEqual((record["courses"]["mdl-90"]["status"], record["courses"]["mdl-90"]["problems"]),
                         ("error", ["Moodle: couldn't update this course"]))
        self.assertIn("Moodle-Abruf fehlgeschlagen: RuntimeError", log)

    def test_moodle_dateiname_mit_ilias_fehlerwort_ist_kein_login(self) -> None:
        """Fehler „login_problem auch aus Moodle-Problemen“ (`ilias_problems = run.problems`): Moodle-Probleme nennen
        den Dateipfad; heißt eine Moodle-Datei z. B. „Login failed – Hinweise.pdf“, darf ein gescheiterter Download nie
        Status „login“ ergeben (die App zeigt dann die ILIAS-Anmeldung und sperrt den Abruf)."""
        message = "Moodle: couldn't download Woche 1/Login failed – Hinweise.pdf (unreachable)"

        def phase(r: Any, _cfg: Any, courses: list[dict[str, Any]], _target: Any, _log: Any) -> dict[str, Any]:
            cid = courses[0]["id"]
            r.start_course(cid)
            r.problems.append({"course": cid, "message": message})
            r.courses[cid]["problems"].append(message)
            r.courses[cid]["status"] = "error"
            r.finish_course(cid)
            return {"login": False, "offline": False}

        for courses in ([MDL_A], [ILIAS_101, MDL_A]):
            with self.subTest(courses=[c["id"] for c in courses]):
                record, _log = run_in_process(self, courses, moodle_phase=phase)
                self.assertEqual((record["status"], record["moodleLogin"]), ("error", False))

    def test_after_pferd_laesst_wartende_moodle_kurse_in_ruhe(self) -> None:
        """Fehler „_after_pferd fasst Moodle-Kurse an“ (Ausnahme für `run.moodle_ids` weggelassen): Nach PFERD warten
        die Moodle-Kurse noch auf ihre Phase; sie dürfen nicht als „error“ (wartend ohne Bericht) bzw. bei Abbruch als
        „cancelled“ markiert werden, sonst zeigt state.json während der Moodle-Phase Fehler für Kurse, die gleich
        laden, und ein Ausfall der Phase lässt sie ohne Text stehen."""
        for cancelled in (False, True):
            with self.subTest(cancelled=cancelled):
                run = sync.Run("manual", [ILIAS_101, MDL_A])
                run.state = lambda **extra: None  # type: ignore[method-assign]
                run.moodle_ids = {"mdl-86"}
                run.start_course("crs-101")
                run.cancelled = cancelled
                sync._after_pferd(run, {"crs-101": {"Added": ["Blatt 1.txt"], "Changed": [], "Deleted": []}})
                self.assertEqual(run.courses["mdl-86"], {"title": "Analysis I", "status": "waiting", "added": 0,
                                                         "changed": 0, "problems": []})
                self.assertEqual(run.courses["crs-101"]["status"], "cancelled" if cancelled else "done")

    def test_reihenfolge_erst_ilias_dann_moodle(self) -> None:
        """Fehler „courses = moodle + ilias“ (sync.sync): Die Kursliste des Laufs (state.json `order`, Reihenfolge im
        Eintrag) folgt dem Ablauf und der Regel der Kursliste: erst die ILIAS-Kurse (PFERD), dann Moodle."""
        keep_data_dir(self)
        cfg = json.loads(CONFIG.read_text())
        cfg.update(username="golden-test", targetDir=str(tests.TARGET_DIR), courses=[ILIAS_101, MDL_A],
                   moodle=MOODLE_BLOCK)
        CONFIG.write_text(json.dumps(cfg))
        seen: list[list[str]] = []
        with mock.patch.object(sync, "_sync", lambda _cfg, courses, _auto, _control: seen.append(
                [c["id"] for c in courses]) or {}):
            sync.sync(False)
        self.assertEqual(seen, [["crs-101", "mdl-86"]])


class MoodleZugangTest(unittest.TestCase):
    """moodle/run.py open_client: stille Neuanmeldung (nur mit Passwort-Anmeldung)."""

    def setUp(self) -> None:
        from studi_sync.moodle import credentials
        from studi_sync.moodle.client import MoodleToken

        credentials.save(ACCOUNT_URL, "student1", MoodleToken("t" * 32))  # nur Token, kein Passwort
        self.addCleanup(credentials.delete, ACCOUNT_URL, "student1")
        self.cfg = {"moodle": MOODLE_BLOCK}

    def test_ohne_passwort_keine_anmeldung(self) -> None:
        """Fehler „relogin ohne Passwort-Prüfung“: Fehlt das Passwort im Schlüsselbund, gibt es keinen
        Anmeldeversuch bei Moodle (ein leerer Versuch zählt dort als Fehlversuch, Kontosperre), sondern gleich
        „token_invalid“ (die App bittet um eine neue Anmeldung)."""
        from studi_sync.moodle import run as mrun

        built: list[Any] = []
        with mock.patch.object(mrun, "MoodleSite", lambda *a, **k: built.append(a) or mock.MagicMock()):
            client = mrun.open_client(self.cfg)
            try:
                self.assertIsNotNone(client.relogin)
                with self.assertRaises(AppError) as cm:
                    client.relogin()
            finally:
                client.close()
        self.assertEqual((cm.exception.code, built), ("token_invalid", []))

    def test_schluesselbund_verweigert_das_passwort(self) -> None:
        """Fehler „Schlüsselbund-Fehler beim Passwort nicht abgefangen“: Verweigert der Schlüsselbund das Passwort für
        die Neuanmeldung, kommt „keychain“ (wie beim Token), keine rohe KeyringError (die als „couldn't update this
        course“ in jedem Kurs endete). test_schluesselbund_verweigert prüft nur das Lesen des Tokens."""
        import keyring.errors

        from studi_sync.moodle import credentials
        from studi_sync.moodle import run as mrun

        def locked(*_a: Any) -> Any:
            raise keyring.errors.KeyringLocked("gesperrt")

        client = mrun.open_client(self.cfg)
        try:
            with mock.patch.object(credentials, "load_password", locked):
                with self.assertRaises(AppError) as cm:
                    client.relogin()
        finally:
            client.close()
        self.assertEqual(cm.exception.code, "keychain")


class MoodleFristenInDerPhaseTest(unittest.TestCase):
    """moodle/run.py sync_in_run: wann die Moodle-Fristen gefragt werden und wie ein Abbruch sie beendet."""

    COURSES = [{"id": "mdl-86", "refId": "86", "title": "Analysis", "folder": "Analysis"}]

    def phase(self, out: dict[str, Any], refresh: Callable[..., Any], run: Optional[Any] = None) -> Any:
        from studi_sync.moodle import deadlines as md
        from studi_sync.moodle import run as mrun

        run = run or sync.Run("manual", self.COURSES)
        run.state = lambda **extra: None  # type: ignore[method-assign]
        with mock.patch.object(mrun, "open_client", lambda _cfg: mock.Mock()), \
                mock.patch.object(mrun, "sync_courses", lambda *_a, **_k: dict(out)), \
                mock.patch.object(md, "refresh", refresh):
            return mrun.sync_in_run(run, {}, self.COURSES, tests.TEST_ROOT / "r27-fristen")

    def test_keine_fristen_nach_fatalem_fehler(self) -> None:
        """Fehler „Fristen auch nach fatalem Fehler“ (`and not out["fatal"]` weggelassen): Ist das Token abgelaufen
        oder Moodle nicht erreichbar, fragt die Phase die Fristen gar nicht erst (sonst ein zweiter Anmeldeversuch
        bzw. bis zu 30 s Warten auf das Zeitlimit)."""
        asked: list[Any] = []
        for fatal in ("token_invalid", "unreachable"):
            with self.subTest(fatal=fatal):
                self.phase({"login": fatal == "token_invalid", "offline": fatal == "unreachable", "fatal": fatal,
                            "network": 1}, lambda *a, **k: asked.append(a))
        self.assertEqual(asked, [])

    def test_stopp_auf_dem_mac_beendet_die_fristen(self) -> None:
        """Fehler „Fristen-Stopp ohne run.cancelled“: Auf dem Mac setzt SIGTERM in der Moodle-Phase nur
        `run.cancelled` (kein SyncControl); die Abbruch-Prüfung der Fristen muss das sehen."""
        from studi_sync.moodle import deadlines as md

        run = sync.Run("manual", self.COURSES)  # control None = Mac
        seen: list[bool] = []

        def refresh(_client: Any, _ids: Any, stop: Callable[[], bool]) -> Any:
            seen.append(stop())
            run.cancelled = True  # SIGTERM kommt, während die Fristen laufen
            seen.append(stop())
            raise md.DeadlinesStopped()

        self.phase({"login": False, "offline": False, "fatal": None, "network": 0}, refresh, run)
        self.assertEqual(seen, [False, True])

    def test_stopp_vor_der_ersten_abfrage(self) -> None:
        """Fehler „Stopp erst nach der Abfrage geprüft“ (moodle/deadlines.py `_Asking.call`): Ist schon abgebrochen,
        wird Moodle gar nicht mehr gefragt. FristenAbbruchTest stoppt erst nach der ersten Abfrage, da fällt die
        Reihenfolge nicht auf."""
        from studi_sync.moodle import deadlines as md

        md.MOODLE_DEADLINES.write_text('{"alt": true}')
        self.addCleanup(md.MOODLE_DEADLINES.unlink, missing_ok=True)
        client = FixtureClient()
        with self.assertRaises(md.DeadlinesStopped):
            md.refresh(client, [c["id"] for c in MANIFEST["courses"]], RECORDED, stop=lambda: True)  # type: ignore[arg-type]
        self.assertEqual(client.calls, [])
        self.assertEqual(md.MOODLE_DEADLINES.read_text(), '{"alt": true}')


class GemerkterPfadTest(unittest.TestCase):
    def test_langer_name_mit_zusatz_bleibt_gemerkt(self) -> None:
        """Fehler „rel_ok ohne Zuschlag für Namenszusätze“ (`len(part) > MAX_PART` statt `MAX_PART + 24`, moodle/files.py):
        Ein Dateiname mit voller Länge (120 Zeichen) bekommt bei einem Namenskonflikt einen Zusatz wie „ (12345)“. Der
        gemerkte Pfad muss das Speichern und Laden des Stands überstehen, sonst gilt die Datei beim nächsten Lauf als
        neu und bekommt womöglich einen anderen Namen (README: „Vergebene Pfade bleiben“)."""
        from studi_sync.moodle import files

        long_name = "a" * 116 + ".pdf"  # 120 Codepunkte, die Regel lässt ihn unverändert
        remote = [files.RemoteFile(12, "resource", 1, "Woche 1", "Folien", "/", long_name, 1, 1, ""),
                  files.RemoteFile(12345, "resource", 1, "Woche 1", "Folien", "/", long_name.upper()[:-4] + ".pdf", 1,
                                   1, "")]
        path = tests.TEST_ROOT / "r27-langer-name.json"
        self.addCleanup(path.unlink, missing_ok=True)
        state = files.load_state(path, 7)
        paths, problems = files.assign_paths(remote, state)
        self.assertEqual(problems, [])
        second = paths[remote[1].key]
        self.assertEqual(second, "Woche 1/" + "A" * 116 + " (12345).pdf")
        files.save_state(path, state)
        again = files.load_state(path, 7)
        self.assertEqual({k: v["path"] for k, v in again["files"].items()}, paths)


class IpadVorpruefungSchalterTest(unittest.TestCase):
    def test_schalter_aus_der_umgebung_wie_sync(self) -> None:
        """Fehler „_precheck liest den Schalter nur aus config.json“: Die Vorprüfung nimmt denselben Schalter wie
        sync.sync() (ORDO_MOODLE vor `moodle.enabled`), sonst lehnt sie einen Abruf ab, den sync zuließe, und
        umgekehrt. IpadVorpruefungTest schaltet nur über das Feld."""
        from studi_sync.appapi import session

        keep_data_dir(self)
        base = {**json.loads(CONFIG.read_text()), "username": "golden-test", "targetDir": str(tests.TARGET_DIR)}
        not_configured = session._fail("not_configured", "Pick at least one course first.")
        CONFIG.write_text(json.dumps({**base, "courses": [MOODLE]}))  # ohne Feld moodle.enabled
        with mock.patch.dict(os.environ, {"ORDO_MOODLE": "1"}):
            self.assertIsNone(session._precheck())
        CONFIG.write_text(json.dumps({**base, "courses": [MOODLE], "moodle": {"enabled": True}}))
        with mock.patch.dict(os.environ, {"ORDO_MOODLE": "0"}):
            self.assertEqual(session._precheck(), not_configured)


class FakeSite:
    """Ersatz für moodle.client.MoodleSite in den Befehlen (kein Netz): `url` ist das wwwroot der Seite."""

    wwwroot = ACCOUNT_URL
    config: dict[str, Any] = {"sitename": "Test-Moodle", "typeoflogin": 1}

    def __init__(self, url: str, session: Any = None) -> None:
        self.url = self.wwwroot

    def check_ready(self) -> None:
        pass

    def login_kind(self) -> str:
        return "password"

    def login_password(self, _username: str, _password: str) -> Any:
        from studi_sync.moodle.client import MoodleToken

        return MoodleToken("t" * 32)

    def close(self) -> None:
        pass


def fake_client(username: Any) -> type:
    class FakeClient:
        def __init__(self, *_a: Any, **_k: Any) -> None:
            pass

        def site_info(self) -> dict[str, Any]:
            return {"userid": 7, "username": username}

        def close(self) -> None:
            pass

    return FakeClient


class HelferBefehleTest(unittest.TestCase):
    """__main__.py cmd_moodle_check / cmd_moodle_login im Testprozess mit ersetzter Moodle-Seite (kein Netz)."""

    def command(self, fn: Callable[[argparse.Namespace], None], stdin: dict[str, Any], site: type = FakeSite,
                client: Optional[type] = None) -> tuple[list[Any], list[Any], Optional[AppError]]:
        from studi_sync import __main__ as cli
        from studi_sync.moodle import client as mclient
        from studi_sync.moodle import credentials

        out: list[Any] = []
        saved: list[Any] = []
        error: Optional[AppError] = None
        with contextlib.ExitStack() as stack:
            stack.enter_context(mock.patch.object(mclient, "MoodleSite", site))
            stack.enter_context(mock.patch.object(cli, "_stdin_json", lambda: stdin))
            stack.enter_context(mock.patch.object(cli, "emit", out.append))
            stack.enter_context(mock.patch.object(credentials, "save", lambda *a, **k: saved.append(a[:2])))
            if client is not None:
                stack.enter_context(mock.patch.object(mclient, "MoodleClient", client))
            try:
                fn(argparse.Namespace())
            except AppError as e:
                error = e
        return out, saved, error

    def test_nicht_speicherbare_adresse(self) -> None:
        """Fehler „moodle-check/moodle-login ohne Adress-Prüfung“: Meldet die Seite ein wwwroot, das Ordo nicht in
        config.json speichern kann (z. B. „…/my“), lehnen beide Befehle ab, bevor etwas gemeldet oder ein Schlüssel
        gespeichert wird. test_adresse_muss_speicherbar_sein prüft nur die Hilfsfunktion selbst."""
        from studi_sync import __main__ as cli

        class OddSite(FakeSite):
            wwwroot = "https://moodle.example.org/my"

        out, _saved, error = self.command(cli.cmd_moodle_check, {"url": "https://moodle.example.org"}, OddSite)
        self.assertEqual((error.code if error else None, out), ("unsupported_address", []))
        out, saved, error = self.command(cli.cmd_moodle_login, {"url": "https://moodle.example.org", "username":
                                         "student1", "password": "pw-test"}, OddSite, fake_client("student1"))
        self.assertEqual((error.code if error else None, out, saved), ("unsupported_address", [], []))

    def test_kontoname_aus_moodle_muss_gueltig_sein(self) -> None:
        """Fehler „Kontoname nur auf None geprüft“ (moodle-login): Liefert Moodle einen leeren Namen oder einen mit
        Leerzeichen, gibt es „moodle_error“ und keinen Schlüssel (config.json könnte ihn nie wiederfinden)."""
        from studi_sync import __main__ as cli

        for real in ("", "student 1", "a\tb"):
            with self.subTest(real=real):
                out, saved, error = self.command(cli.cmd_moodle_login, {"url": ACCOUNT_URL, "username": "student1",
                                                 "password": "pw-test"}, client=fake_client(real))
                self.assertEqual((error.code if error else None, out, saved), ("moodle_error", [], []))
        out, saved, error = self.command(cli.cmd_moodle_login, {"url": ACCOUNT_URL, "username": "Student1",
                                         "password": "pw-test"}, client=fake_client("student1"))
        self.assertIsNone(error)
        self.assertEqual(saved, [(ACCOUNT_URL, "student1")])

    def test_hoechstens_zehn_anbieter_ohne_unsichtbare_zeichen(self) -> None:
        """Fehler „Anbieter ohne Obergrenze“ und „_moodle_text entfernt nur Cc“ (moodle-check): höchstens zehn
        Anmelde-Anbieter, Namen ohne Format-Zeichen wie U+202E (dreht Text um) oder U+200B; der Live-Test hat keine
        Anbieter."""
        from studi_sync import __main__ as cli

        class ManySite(FakeSite):
            config = {"sitename": "Uni‮Köln​", "typeoflogin": 1,
                      "identityproviders": [{"name": f"Anbieter {i}​"} for i in range(15)]}

        out, _saved, error = self.command(cli.cmd_moodle_check, {"url": ACCOUNT_URL}, ManySite)
        self.assertIsNone(error)
        self.assertEqual(out[0]["providers"], [f"Anbieter {i}" for i in range(10)])
        self.assertEqual(out[0]["siteName"], "UniKöln")
        from studi_sync.moodle import account  # seit R29 dort (gemeinsam für Helfer und iPad)

        self.assertEqual(account.site_text("A­B⁦C⁩"), "ABC")  # weiches Trennzeichen, Isolat-Zeichen

    def test_abmelden_mit_ungueltiger_adresse_ueber_stdin(self) -> None:
        """Fehler „moodle-logout fängt AppError nicht ab“ (nur ValueError): Eine ungültige Adresse über stdin (mit
        gültigem Namen) wirft in credentials.account AppError; das Abmelden muss trotzdem gelingen und den Schlüssel des
        Kontos aus config.json löschen. Der Live-Test schickt nur leere Namen (ValueError kommt vor der Adresse)."""
        from studi_sync import __main__ as cli
        from studi_sync.moodle import credentials
        from studi_sync.moodle.client import MoodleToken

        keep_data_dir(self)
        CONFIG.write_text(json.dumps({**json.loads(CONFIG.read_text()), "moodle": MOODLE_BLOCK}))
        for stdin in ({"url": "x y", "username": "student1"}, {"url": "http://moodle.example.org", "username": "s1"}):
            with self.subTest(stdin=stdin):
                credentials.save(ACCOUNT_URL, "student1", MoodleToken("t" * 32))
                self.addCleanup(credentials.delete, ACCOUNT_URL, "student1")
                out: list[Any] = []
                with mock.patch.object(cli, "_stdin_json", lambda: stdin), mock.patch.object(cli, "emit", out.append):
                    cli.cmd_moodle_logout(argparse.Namespace())
                self.assertEqual(out, [{"type": "result", "ok": True}])
                self.assertIsNone(credentials.load_token(ACCOUNT_URL, "student1"))


if __name__ == "__main__":
    unittest.main()

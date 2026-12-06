import tests  # noqa: F401  Gerüst zuerst: eigener Datenordner, kein ORDO_MOODLE (test_harness verlangt das)

"""Lücken aus dem Test der Tests R39 (Runden 37 und 38: Stop beendet hängende Moodle-Anfragen über die Socket-Liste der
Sitzung, Anmeldung über die Seite der Hochschule (SSO) im Helfer und im Fenster der Mac-App). Jeder Test hier findet
einen eingebauten Fehler, den die bisherigen Tests nicht bemerkten; im Docstring steht der Fehler. Alle laufen ohne
Test-Moodle: hängende Server auf 127.0.0.1, nachgebaute Seiten, Clients und Electron."""

import argparse
import base64
import contextlib
import hashlib
import io
import json
import os
import shutil
import signal
import socket
import ssl
import subprocess
import threading
import time
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from studi_sync.common import CONFIG, LOGS, AppError
from studi_sync.moodle import client as mclient
from studi_sync.moodle import sso
from studi_sync.moodle.client import MoodleClient, MoodleToken
from tests.test_abbruch_r37 import COURSE, TOKEN, HangingServer, run_in_thread
from tests.test_gaps_r27 import MDL_A, keep_data_dir
from tests.test_moodle_sso_app import FINISHED, IPC_NODE, REDIRECT, STARTED, WINDOW_NODE

NODE = shutil.which("node")
REPO = Path(__file__).resolve().parents[3]
WWW = "https://moodle.example.org"
PASSPORT = "0123456789abcdef0123456789abcdef"


def redirect_for(root: str, token: str = "a" * 32, private: str | None = None, passport: str = PASSPORT) -> str:
    siteid = hashlib.md5((root + passport).encode()).hexdigest()
    payload = f"{siteid}:::{token}" + (f":::{private}" if private is not None else "")
    return "moodlemobile://token=" + base64.b64encode(payload.encode()).decode()


# ====================================================================== client.py: Socket-Liste der Sitzung

class SocketListeR39Test(unittest.TestCase):
    """`_Sockets` direkt, mit echten verbundenen TCP-Sockets auf 127.0.0.1 (Abbruch sichtbar am Gegenüber: EOF)."""

    def pair(self) -> tuple[socket.socket, socket.socket]:
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(("127.0.0.1", 0))
        srv.listen(1)
        a = socket.create_connection(srv.getsockname(), timeout=5)
        b, _ = srv.accept()
        srv.close()
        for s in (a, b):
            self.addCleanup(s.close)
        b.settimeout(3)
        return a, b

    def assert_shut(self, peer: socket.socket) -> None:
        """Gegenüber sieht das Ende der Verbindung (b""); sonst läuft recv in die Zeitgrenze (3 s)."""
        self.assertEqual(peer.recv(1), b"")

    def test_tls_zustand_bleibt_beim_abbruch(self) -> None:
        """Fehler „`sock.shutdown` statt `socket.socket.shutdown(sock, …)`“: Bei TLS-Sockets setzt `SSLSocket.shutdown`
        den TLS-Zustand (`_sslobj`) auf None, den ein anderer Thread gerade zum Lesen benutzt (Docstring von `_Sockets`).
        Der TLS-Test in test_abbruch_r37 merkt das nicht, weil beide Wege dort mit einem Verbindungsfehler enden."""
        a, b = self.pair()
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        tls = ctx.wrap_socket(a, do_handshake_on_connect=False)
        self.addCleanup(tls.close)
        self.assertIsNotNone(tls._sslobj)  # type: ignore[attr-defined]
        reg = mclient._Sockets()
        reg.add(tls)
        reg.abort()
        self.assertIsNotNone(tls._sslobj, "TLS-Zustand beim Abbruch weggeworfen")  # type: ignore[attr-defined]
        self.assert_shut(b)

    def test_nur_echte_sockets_gemerkt(self) -> None:
        """Fehler „Typprüfung in add nur auf None“: Bei https über einen https-Proxy ist `conn.sock` ein urllib3-
        `SSLTransport`, kein `socket.socket`. Gemerkt ließe ihn `abort()` an `socket.socket.shutdown` mit TypeError
        scheitern (im Signal-Handler!); er gehört nicht in die Liste."""
        class Transport:
            def fileno(self) -> int:
                return 7

        reg = mclient._Sockets()
        reg.add(Transport())
        reg.add(None)
        self.assertEqual(reg._socks, [])
        reg.abort()  # kein TypeError

    def test_abbruch_setzt_merkzeichen_vor_dem_lesen_der_liste(self) -> None:
        """Fehler „abort setzt `aborted` erst nach dem Schließen“: Meldet ein Download-Thread genau dann eine Verbindung,
        während `abort()` die Liste liest, sieht `add` das Merkzeichen noch nicht und `abort` die Verbindung nicht mehr:
        sie bleibt offen und hängt bis zum Zeitlimit (Reihenfolge laut Docstring: erst Merkzeichen, dann Liste)."""
        reg = mclient._Sockets()
        old, _old_peer = self.pair()
        new, new_peer = self.pair()
        reg.add(old)

        class Concurrent(list):  # type: ignore[type-arg]
            fired = False

            def __iter__(self) -> Any:
                snapshot = list(super().__iter__())
                if not self.fired:
                    self.fired = True
                    reg.add(new)  # „gleichzeitig“ aus einem anderen Thread
                return iter(snapshot)

        reg._socks = Concurrent(reg._socks)
        reg.abort()
        self.assert_shut(new_peer)

    def test_add_haengt_erst_an_und_prueft_dann(self) -> None:
        """Fehler „add prüft `aborted` vor dem Anhängen“: Kommt der Stop zwischen Prüfung und Anhängen, liest `abort` die
        Liste ohne die neue Verbindung und `add` hat schon „nicht abgebrochen“ gesehen: Verbindung bleibt offen."""
        reg = mclient._Sockets()

        class StopOnEnter:
            done = False

            def __enter__(self) -> None:
                if not self.done:
                    self.done = True
                    reg.abort()  # Stop aus dem Signal-Handler genau jetzt

            def __exit__(self, *_a: Any) -> bool:
                return False

        reg._lock = StopOnEnter()  # type: ignore[assignment]
        new, new_peer = self.pair()
        reg.add(new)
        self.assert_shut(new_peer)


class SocksR39Test(unittest.TestCase):
    """`_AbortableAdapter.proxy_manager_for` mit SOCKS-Proxys. PySocks ist nicht installiert (keine neue Abhängigkeit),
    deshalb ist requests' `SOCKSProxyManager` nachgebaut: Er hat eigene Verbindungs-Klassen, die bleiben müssen."""

    def manager(self, proxy: str) -> Any:
        class FakeSocks:
            def __init__(self, _proxy: str, **_kw: Any) -> None:
                self.pool_classes_by_scheme = {"http": "socks-http", "https": "socks-https"}

            def clear(self) -> None:  # Session.close räumt Proxy-Manager auf
                pass

        session = mclient._session(None)
        self.addCleanup(session.close)
        adapter = session.get_adapter("https://moodle.example.org")
        with mock.patch("requests.adapters.SOCKSProxyManager", FakeSocks):
            return adapter.proxy_manager_for(proxy)

    def test_socks_behaelt_eigene_verbindungen(self) -> None:
        """Fehler „SOCKS-Ausnahme fehlt / nur klein geschrieben / nur socks5“: Sonst ersetzt Ordo die SOCKS-Verbindungen
        durch einfache HTTP-Verbindungen, und jede Anfrage über einen SOCKS-Proxy (requests nimmt `socks4`, `socks4a`,
        `socks5`, `socks5h`, Schema in beliebiger Schreibweise) ginge als HTTP an den Proxy."""
        for proxy in ("socks5://127.0.0.1:1080", "socks5h://127.0.0.1:1080", "socks4://127.0.0.1:1080",
                      "SOCKS5://127.0.0.1:1080"):
            with self.subTest(proxy=proxy):
                self.assertEqual(self.manager(proxy).pool_classes_by_scheme,
                                 {"http": "socks-http", "https": "socks-https"})

    def test_http_proxy_bekommt_abbrechbare_verbindungen(self) -> None:
        """Gegenprobe (kein eigener Fehler): ein HTTP-Proxy bekommt die eigenen Pool-Klassen."""
        manager = self.manager("http://127.0.0.1:3128")
        self.assertEqual(set(manager.pool_classes_by_scheme), {"http", "https"})
        tls = manager.pool_classes_by_scheme["https"].ConnectionCls
        self.assertTrue(issubclass(tls, mclient.urllib3.connection.HTTPSConnection))
        self.assertIsNot(tls, mclient.urllib3.connection.HTTPSConnection)  # die eigene, abbrechbare Verbindung


# ====================================================================== sync.py / run.py: Stop im Lauf

class StopImLaufR39Test(unittest.TestCase):
    def test_fehler_eines_hakens_haelt_die_anderen_nicht_auf(self) -> None:
        """Fehler „abort_moodle ohne try“: Ein Haken, der wirft, darf den Abbruch der übrigen nie verhindern; auf dem Mac
        liefe die Ausnahme sonst aus dem SIGTERM-Handler mitten in den Abruf (Kommentar in `abort_moodle`)."""
        from studi_sync import sync

        run = sync.Run("manual", [])
        seen: list[str] = []

        def broken() -> None:
            raise RuntimeError("kaputt")

        run.add_moodle_abort(broken)
        run.add_moodle_abort(lambda: seen.append("zweiter"))
        run.abort_moodle()
        self.assertEqual(seen, ["zweiter"])

    def test_alle_haken_laufen(self) -> None:
        """Fehler „abort_moodle ruft nur den letzten Haken“: Jede angemeldete Moodle-Sitzung wird beendet."""
        from studi_sync import sync

        run = sync.Run("manual", [])
        seen: list[int] = []
        run.add_moodle_abort(lambda: seen.append(1))
        run.add_moodle_abort(lambda: seen.append(2))
        run.abort_moodle()
        self.assertEqual(seen, [1, 2])

    def test_sigterm_setzt_cancelled_vor_dem_beenden_der_anfragen(self) -> None:
        """Fehler „on_term setzt run.cancelled erst nach abort_moodle“: Die geschlossene Verbindung weckt Download-Threads
        sofort; die fragen `should_stop()` (→ `run.cancelled`). Ist das noch False, meldet der Kurs „couldn't download …
        (unreachable)“ statt still abzubrechen. Der Haken muss `run.cancelled` schon gesetzt sehen. (Handler aus `_sync`
        abgefangen, kein echtes Signal; die Moodle-Phase ist nachgestellt.)"""
        from studi_sync import sync

        keep_data_dir(self)
        LOGS.mkdir(parents=True, exist_ok=True)
        handlers: dict[int, Any] = {}
        seen: list[bool] = []

        def phase(_cfg: Any, _courses: Any, _auto: Any, run: Any, _log: Any) -> dict[str, Any]:
            run.moodle_phase = True
            run.add_moodle_abort(lambda: seen.append(run.cancelled))
            handlers[signal.SIGTERM](signal.SIGTERM, None)  # Stop in der App, während eine Moodle-Anfrage hängt
            return {"status": "cancelled"}

        cfg = {"targetDir": str(tests.TEST_ROOT / "r39-on-term" / "Uni"), "randomDelayMin": 0, "courses": [MDL_A]}
        with mock.patch.object(sync.signal, "signal", lambda sig, fn: handlers.__setitem__(sig, fn)), \
                mock.patch.object(sync, "_sync_logged", phase):
            sync._sync(cfg, [MDL_A], False, None)
        self.assertEqual(seen, [True])

    def test_eigenstaendiger_lauf_bricht_haengende_anfrage_ab(self) -> None:
        """Fehler „run_once meldet den Client nicht zum Abbruch an“ (`_abort_on_stop` fehlt in run_once): Der eigenständige
        Moodle-Lauf (iPad-Weg, später `moodle-sync`) wartet sonst nach dem Stop bis zum Lese-Zeitlimit (30 s). Die Tests
        in test_abbruch_r37 gehen nur durch `sync.sync` (sync_in_run)."""
        from studi_sync import sync
        from studi_sync.moodle import run as mrun

        srv = HangingServer()
        self.addCleanup(srv.close)
        mc = MoodleClient(f"http://localhost:{srv.port}", MoodleToken(TOKEN))
        self.addCleanup(mc.close)
        control = sync.SyncControl()
        target = tests.TEST_ROOT / "r39-run-once" / "Uni"
        t, out = run_in_thread(lambda: mrun.run_once(mc, [COURSE], target, control=control, write=False))
        self.assertTrue(srv.got.wait(10), "Anfrage kam nicht an")
        started = time.monotonic()
        control.cancel()
        t.join(5)
        self.assertFalse(t.is_alive(), "Stop wartete auf das Zeitlimit")
        self.assertLess(time.monotonic() - started, 3)
        self.assertEqual(out["result"]["status"], "cancelled", repr(out))


class KopfDannStill:
    """Antwortet mit Kopf und den ersten Bytes einer größeren Datei und hält dann still (Server bricht mitten im
    Download ab, hängt aber die Verbindung nicht auf)."""

    def __init__(self) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(4)
        self.port = self.sock.getsockname()[1]
        self.open: list[socket.socket] = []
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        try:
            conn, _ = self.sock.accept()
        except OSError:
            return
        self.open.append(conn)
        data = b""
        while b"\r\n\r\n" not in data:
            chunk = conn.recv(4096)
            if not chunk:
                return
            data += chunk
        conn.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: application/pdf\r\nContent-Length: 100000\r\n\r\n" + b"%PDF-" * 2)
        while conn.recv(4096):  # halten, bis der Client schließt
            pass

    def close(self) -> None:
        self.sock.close()
        for c in self.open:
            c.close()


class DownloadAbbruchR39Test(unittest.TestCase):
    def test_stop_mitten_im_download(self) -> None:
        """Fehler „Abbruch mitten im Block meldet unreachable“ (in `download` fehlt `if should_stop(): raise
        DownloadStopped()` im except um iter_content): Stop, während der Server nach dem Kopf nichts mehr schickt; die
        geschlossene Verbindung ist dann kein Netzfehler („couldn't download … (unreachable)“), sondern DownloadStopped,
        und die Temp-Datei ist weg. test_abbruch_r37 prüft nur den Abbruch vor dem Antwortkopf."""
        from studi_sync.moodle import files

        srv = KopfDannStill()
        self.addCleanup(srv.close)
        mc = MoodleClient(f"http://localhost:{srv.port}", MoodleToken(TOKEN))
        self.addCleanup(mc.close)
        folder = tests.TEST_ROOT / "r39-download-mitten"
        folder.mkdir(parents=True, exist_ok=True)
        self.addCleanup(shutil.rmtree, folder, True)
        f = files.RemoteFile(cmid=1, modname="resource", section_id=1, section_name="Woche 1", module="Skript",
                             filepath="/", filename="Skript.pdf", filesize=100000, timemodified=1,
                             fileurl=f"http://localhost:{srv.port}/webservice/pluginfile.php/1/mod_resource/content/0/Skript.pdf")
        stop = threading.Event()
        headers = threading.Event()
        t, out = run_in_thread(lambda: files.download(mc, f, folder, should_stop=stop.is_set,
                                                      on_response=lambda r: r is not None and headers.set()))
        self.assertTrue(headers.wait(10), "kein Antwortkopf")
        stop.set()
        mc.abort()
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertIsInstance(out.get("error"), files.DownloadStopped, repr(out))
        self.assertEqual([p.name for p in folder.iterdir()], [])


# ====================================================================== sso.py: Umleitung prüfen

class UmleitungR39Test(unittest.TestCase):
    def code(self, url: str, root: str = WWW) -> str:
        with self.assertRaises(AppError) as cm:
            sso.parse_redirect(url, root, PASSPORT)
        return cm.exception.code

    def test_token_gross_geschrieben(self) -> None:
        """Fehler „`token=` nur klein“: Das Schema darf groß geschrieben sein, ebenso `token=` (Prüfung ohne Rücksicht auf
        Groß/klein wie beim Schema)."""
        good = redirect_for(WWW)
        self.assertEqual(sso.parse_redirect(good.replace("token=", "TOKEN="), WWW, PASSPORT)[0], "a" * 32)

    def test_base64_streng(self) -> None:
        """Fehler „b64decode ohne validate“: Fremde Zeichen mitten im base64 („****“, z. B. abgeschnittene oder verfälschte
        Umleitung) werden nicht still übergangen, sondern abgelehnt."""
        b64 = redirect_for(WWW).split("token=", 1)[1]
        broken = "moodlemobile://token=" + b64[:20] + "****" + b64[20:]
        self.assertEqual(self.code(broken), "sso_failed")

    def test_siteid_mit_schraegstrich_am_ende(self) -> None:
        """Fehler „siteid mit wwwroot ohne „/““: Moodle rechnet `siteid` mit dem rohen `$CFG->wwwroot`, auch wenn er auf
        „/“ endet (Docstring von root_ok); die Prüfung muss genau diesen Text nehmen."""
        root = WWW + "/"
        self.assertEqual(sso.parse_redirect(redirect_for(root), root, PASSPORT)[0], "a" * 32)

    def test_token_bis_128_zeichen(self) -> None:
        """Fehler „Token höchstens 64 Zeichen“: Grenze ist 128 (Token und privates Token), 129 wird abgelehnt."""
        self.assertEqual(sso.parse_redirect(redirect_for(WWW, "a" * 128, "P" * 128), WWW, PASSPORT), ("a" * 128, "P" * 128))
        self.assertEqual(self.code(redirect_for(WWW, "a" * 129)), "sso_failed")
        self.assertEqual(self.code(redirect_for(WWW, "a" * 32, "P" * 129)), "sso_failed")

    def test_privates_token_wird_geprueft(self) -> None:
        """Fehler „privates Token nicht geprüft“: Auch das dritte Teil darf nur Buchstaben und Ziffern haben (es landet im
        Schlüsselbund und später in Anfragen)."""
        self.assertEqual(self.code(redirect_for(WWW, "a" * 32, "P" * 10 + "&x=1")), "sso_failed")


class RohwertR39Test(unittest.TestCase):
    def test_root_ok_vergleicht_das_schema(self) -> None:
        """Fehler „root_ok ohne Schema-Vergleich“: Ein roher wwwroot mit http statt https gehört nicht zur geprüften
        Adresse; sonst baute `start` die Startadresse auf http (Anmeldung im Klartext)."""
        self.assertFalse(sso.root_ok("http://moodle.example.org", WWW))
        self.assertTrue(sso.root_ok("HTTPS://moodle.example.org", WWW))

    def test_root_ok_mit_punkt_am_ende(self) -> None:
        """Fehler „root_ok ohne Punkt am Ende“: „moodle.example.org.“ (voll qualifiziert) ist dieselbe Seite; sonst
        passte siteid bei solchen Seiten nie (Fallback auf die geprüfte Form)."""
        self.assertTrue(sso.root_ok("https://moodle.example.org./", WWW))


class StartR39Test(unittest.TestCase):
    """sso.start mit nachgebauter Seite (wie test_moodle_sso.StartTest, ohne Netz)."""

    def start(self, cfg: dict[str, Any]) -> dict[str, Any]:
        class Site:
            def __init__(self, url: str) -> None:
                self.url = WWW
                self.config = cfg

            def check_ready(self) -> None:
                pass

            def close(self) -> None:
                pass

        with mock.patch("studi_sync.moodle.client.MoodleSite", Site):
            return sso.start(WWW)

    def unavailable(self, cfg: dict[str, Any]) -> None:
        with self.assertRaises(AppError) as cm:
            self.start(cfg)
        self.assertEqual(cm.exception.code, "sso_unavailable")

    def assert_default_launch(self, launchurl: str) -> None:
        got = self.start({"typeoflogin": 2, "launchurl": launchurl})
        self.assertTrue(got["launchUrl"].startswith(WWW + "/admin/tool/mobile/launch.php?service="), got["launchUrl"])

    def test_launchurl_auf_anderem_host_mit_gleichem_anfang(self) -> None:
        """Fehler „launchurl nur mit startswith(wwwroot) ohne „/““: „https://moodle.example.org.evil.example/…“ beginnt
        mit dem wwwroot, ist aber ein anderer Host; das Fenster öffnete dann eine fremde Anmeldeseite."""
        self.assert_default_launch("https://moodle.example.org.evil.example/admin/tool/mobile/launch.php")

    def test_launchurl_nur_tool_mobile(self) -> None:
        """Fehler „launchurl endet nur auf launch.php“: Nur `…/tool/mobile/launch.php` (umbenannter Admin-Ordner erlaubt)."""
        self.assert_default_launch(WWW + "/mod/evil/launch.php")

    def test_launchurl_ohne_backslash_und_punktpfade(self) -> None:
        """Fehler „launchurl: Backslash / „/../“ / „/./“ erlaubt“: Browser lesen „\\“ als „/“ und lösen Punkt-Teile auf;
        solche Adressen landen woanders als geprüft."""
        for launch in (WWW + "/x\\..\\admin/tool/mobile/launch.php", WWW + "/admin/../../tool/mobile/launch.php",
                       WWW + "/./tool/mobile/launch.php"):
            with self.subTest(launch=launch):
                self.assert_default_launch(launch)

    def test_ohne_typeoflogin_wie_passwort(self) -> None:
        """Fehler „typeoflogin fehlt → SSO“: Ohne Angabe gilt wie bei `login_kind` typeoflogin 1 (Passwort); ohne
        OAuth2-Anbieter lässt launch.php keine App herein."""
        self.unavailable({"identityproviders": []})

    def test_anbieter_gemischt_und_leer(self) -> None:
        """Fehler „all statt any“: Ein OAuth2-Anbieter neben einem SAML-Knopf reicht; keine Anbieter heißt nicht erlaubt."""
        mixed = [{"name": "SAML", "url": WWW + "/auth/saml2/login.php"},
                 {"name": "Uni", "url": WWW + "/auth/oauth2/login.php?id=1"}]
        self.assertEqual(self.start({"typeoflogin": 1, "identityproviders": mixed})["url"], WWW)
        self.unavailable({"typeoflogin": 1, "identityproviders": []})

    def test_ohne_anbieterliste(self) -> None:
        """Fehler „identityproviders ohne Listenprüfung“: Fehlt die Liste (ältere Moodle-Seiten), gibt es einen klaren
        Fehler statt TypeError („internal“)."""
        self.unavailable({"typeoflogin": 1})
        self.unavailable({"typeoflogin": 1, "identityproviders": None})


class FinishR39Test(unittest.TestCase):
    """sso.finish mit nachgebautem Client (wie test_moodle_sso.StartTest.test_finish_rechnet_mit_rohem_wwwroot)."""

    def finish(self, username: Any, redirect: str) -> dict[str, Any]:
        class Client:
            def __init__(self, *_a: Any, **_k: Any) -> None:
                pass

            def site_info(self) -> dict[str, Any]:
                return {"username": username}

            def close(self) -> None:
                pass

        with mock.patch("studi_sync.moodle.client.MoodleClient", Client):
            return sso.finish(WWW, PASSPORT, redirect)

    def test_kontoname_wird_geprueft(self) -> None:
        """Fehler „Kontoname aus site_info nicht geprüft“: Leerer, fehlender oder Name mit Leerzeichen → moodle_error,
        nichts im Schlüsselbund (sonst Konto „None@…“ oder ValueError → „internal“)."""
        from studi_sync.moodle import credentials

        for name in (None, "", "stu dent", 5):
            with self.subTest(name=name), self.assertRaises(AppError) as cm:
                self.finish(name, redirect_for(WWW))
            self.assertEqual(cm.exception.code, "moodle_error")
        self.assertIsNone(credentials.load_token(WWW, "None"))

    def test_privates_token_wird_gespeichert(self) -> None:
        """Fehler „finish speichert das private Token nicht“: Über https gibt Moodle es direkt nach der Anmeldung mit;
        es gehört mit ins Schlüsselbund (das Test-Moodle läuft auf http und liefert keins)."""
        from studi_sync.moodle import credentials

        self.addCleanup(credentials.delete, WWW, "student1")
        self.finish("student1", redirect_for(WWW, "a" * 32, "P" * 64))
        token = credentials.load_token(WWW, "student1")
        self.assertEqual((token.token, token.privatetoken), ("a" * 32, "P" * 64))  # type: ignore[union-attr]

    def test_schluesselbund_fehler(self) -> None:
        """Fehler „Schlüsselbund-Fehler nicht abgefangen“: Verweigert der Schlüsselbund das Speichern, kommt „keychain“
        mit Text für den Mac, nicht „internal“."""
        import keyring.errors

        def refuse(*_a: Any, **_k: Any) -> None:
            raise keyring.errors.KeyringError("verweigert")

        with mock.patch("studi_sync.moodle.credentials.save", refuse), self.assertRaises(AppError) as cm:
            self.finish("student1", redirect_for(WWW))
        self.assertEqual(cm.exception.code, "keychain")
        self.assertIn("Mac", cm.exception.message)


class HelferBefehlR39Test(unittest.TestCase):
    def test_sso_finish_gibt_siteroot_weiter(self) -> None:
        """Fehler „moodle-sso-finish übergibt siteRoot nicht“: Ohne den rohen wwwroot passt `siteid` bei Seiten mit
        „:443“, Großbuchstaben oder „/“ am Ende nie. test_helfer_befehle merkt es nicht: beim Test-Moodle sind Rohwert
        und geprüfte Adresse gleich."""
        from studi_sync import __main__ as cli

        seen: dict[str, Any] = {}

        def fake_finish(url: Any, passport: Any, redirect: Any, device: str = "Mac", site_root: Any = None) -> Any:
            seen.update(url=url, passport=passport, redirect=redirect, site_root=site_root)
            return {"url": url, "username": "student1", "login": "sso"}

        payload = {"url": WWW, "siteRoot": "https://Moodle.Example.org:443", "passport": PASSPORT,
                   "redirect": "moodlemobile://token=QUJD"}
        out = io.StringIO()
        with mock.patch("studi_sync.moodle.sso.finish", fake_finish), \
                mock.patch.object(cli.sys, "stdin", io.StringIO(json.dumps(payload))), contextlib.redirect_stdout(out):
            cli.cmd_moodle_sso_finish(argparse.Namespace())
        self.assertEqual(seen, {"url": WWW, "passport": PASSPORT, "redirect": payload["redirect"],
                                "site_root": payload["siteRoot"]})
        self.assertEqual(json.loads(out.getvalue())["login"], "sso")


# ====================================================================== desktop/lib/moodle-sso.js: Fenster

SEQ_WINDOW_NODE = r"""
const [ssoPath] = process.argv.slice(1);
const delays = [];
const realSetTimeout = global.setTimeout;
global.setTimeout = (fn, ms, ...rest) => { delays.push(ms); return realSetTimeout(fn, ms, ...rest); };
const { openSsoWindow } = require(ssoPath);
const partitions = [];
class Ses { setPermissionRequestHandler() {} on() {} clearStorageData() { return Promise.resolve(); } }
const session = { fromPartition(p) { partitions.push(p); return new Ses(); } };
const wins = [];
class Win {
  constructor() { this.h = {}; const self = this; this.webContents = { on(n, f) { self.h[n] = f; }, setWindowOpenHandler() {} }; wins.push(this); }
  on() {} isDestroyed() { return false; } destroy() {} setTitle() {} loadURL() { return Promise.resolve(); }
}
(async () => {
  const outs = [];
  for (let i = 0; i < 2; i++) {
    const p = openSsoWindow({ BrowserWindow: Win, session, launchUrl: "http://localhost:8360/admin/tool/mobile/launch.php?x" });
    wins[wins.length - 1].h["will-redirect"]({ preventDefault() {} }, "moodlemobile://token=QUJD");
    outs.push(await p);
  }
  process.stdout.write(JSON.stringify({ outs, partitions, delays }));
})();
"""


@unittest.skipUnless(NODE, "node fehlt")
class FensterR39Test(unittest.TestCase):
    def window(self, events: list[list[str]], timeout: float = 30, **extra: Any) -> tuple[Any, Any]:
        sc = {"events": events, **extra}
        r = subprocess.run(["node", "-e", WINDOW_NODE, str(REPO / "desktop/lib/moodle-sso.js"), json.dumps(sc)],
                           capture_output=True, text=True, timeout=timeout)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        return res["out"], res["log"]

    def test_fremdes_schema_gross_geschrieben(self) -> None:
        """Fehler „fremdes App-Schema nur klein erkannt“: Schemata sind nicht groß/klein-empfindlich; „UniApp://token=…“
        muss genauso verworfen werden, sonst wartet das Fenster bis zum Zeitlimit und sagt „took too long“."""
        out, log = self.window([["will-redirect", "UniApp://token=QUJD"]], timeoutMs=300)
        self.assertEqual(out["code"], "sso_unavailable")
        self.assertEqual(log["prevented"], ["UniApp://token=QUJD"])

    def test_https_ist_kein_fremdes_app_schema(self) -> None:
        """Fehler „https://token=… zählt als fremdes Schema“: Eine https-Adresse, deren Host mit „token=“ beginnt, passt
        zwar auf das Muster „<schema>://token=“, ist aber eine normale Seite und bricht die Anmeldung nicht ab."""
        out, log = self.window([["will-navigate", "https://token=x.example/login"], ["will-redirect", REDIRECT]])
        self.assertEqual(out, {"ok": True, "url": REDIRECT})
        self.assertEqual(log["prevented"], [REDIRECT])

    def test_aufraeumen_nur_einmal(self) -> None:
        """Fehler „finish ohne done-Sperre“: Electron meldet nach `destroy()` noch „closed“; die Sitzung wird trotzdem nur
        einmal geleert und das Fenster nur einmal zerstört."""
        out, log = self.window([["will-redirect", REDIRECT], ["closed", ""]])
        self.assertEqual(out, {"ok": True, "url": REDIRECT})
        self.assertEqual(log["cleared"], 1)

    def test_zeitlimit_wird_gestoppt(self) -> None:
        """Fehler „clearTimeout fehlt“: Nach der Anmeldung läuft kein Zeitlimit-Timer weiter (Node beendet sich sofort,
        statt mit timeoutMs = 60 s zu warten)."""
        started = time.monotonic()
        try:
            out, _ = self.window([["will-redirect", REDIRECT]], timeout=20, timeoutMs=60_000)
        except subprocess.TimeoutExpired:
            self.fail("Zeitlimit-Timer läuft nach der Anmeldung weiter")
        self.assertEqual(out, {"ok": True, "url": REDIRECT})
        self.assertLess(time.monotonic() - started, 15)

    def test_titel_ohne_host_bleibt(self) -> None:
        """Fehler „Titel auch ohne Host“: Seiten ohne Host (about:blank, data:) dürfen den Titel nicht auf
        „Sign in to Moodle · “ setzen; es bleibt der letzte Host."""
        out, log = self.window([["did-navigate", "about:blank"], ["did-navigate", "data:text/html,x"],
                                ["will-redirect", REDIRECT]])
        self.assertEqual(log["titles"], ["Sign in to Moodle · localhost:8360"])

    def test_neues_fenster_mit_fremdem_schema(self) -> None:
        """Fehler „setWindowOpenHandler ohne fremdes App-Schema“: Öffnet die Seite die Umleitung für eine andere App in
        einem neuen Fenster (target=_blank), bricht Ordo verständlich ab statt bis zum Zeitlimit zu warten."""
        out, log = self.window([["open", "uniapp://token=QUJD"]], timeoutMs=300)
        self.assertEqual(out["code"], "sso_unavailable")
        self.assertEqual(log["openResult"], {"action": "deny"})

    def test_neues_fenster_nur_http(self) -> None:
        """Fehler „neues Fenster: jedes Schema laden“: Nur http(s) wird im Anmeldefenster geladen, nie file:, javascript:
        oder data:."""
        out, log = self.window([["open", "file:///etc/hosts"], ["open", "javascript:alert(1)"],
                                ["will-redirect", REDIRECT]])
        self.assertEqual(out, {"ok": True, "url": REDIRECT})
        self.assertEqual(log["loads"], ["http://localhost:8360/admin/tool/mobile/launch.php?x"])

    def test_neues_fenster_nach_dem_ende(self) -> None:
        """Fehler „neues Fenster auch nach dem Ende laden“: Nach der Anmeldung ist das Fenster zerstört; Electron würfe bei
        loadURL „Object has been destroyed“."""
        out, log = self.window([["will-redirect", REDIRECT], ["open", "https://idp.uni.example/x"]])
        self.assertEqual(out, {"ok": True, "url": REDIRECT})
        self.assertEqual(log["loads"], ["http://localhost:8360/admin/tool/mobile/launch.php?x"])

    def test_standard_zeitlimit_und_partition_je_anmeldung(self) -> None:
        """Fehler „Standard-Zeitlimit 15 s statt 15 min“ und „Partition nicht je Anmeldung neu“: main.js gibt kein
        timeoutMs mit (Anmeldung mit Duo braucht Minuten), und jede Anmeldung bekommt eine eigene Sitzung."""
        r = subprocess.run(["node", "-e", SEQ_WINDOW_NODE, str(REPO / "desktop/lib/moodle-sso.js")],
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, 0, r.stderr)
        res = json.loads(r.stdout)
        self.assertEqual([o["ok"] for o in res["outs"]], [True, True])
        self.assertEqual(res["delays"], [15 * 60_000, 15 * 60_000])
        self.assertEqual(len(set(res["partitions"])), 2)
        self.assertTrue(all(p.startswith("moodle-sso-") for p in res["partitions"]))


# ====================================================================== desktop/lib/moodle-ipc.js: ssoLogin

SEQ_IPC_NODE = r"""
const [ipcPath, scenarioJson] = process.argv.slice(1);
const { createMoodleIpc } = require(ipcPath);
const sc = JSON.parse(scenarioJson);
const calls = [];
const opened = [];
let n = 0;
const ipc = createMoodleIpc({
  runHelper: async (packaged, args, opts) => {
    n += 1;
    calls.push({ args, stdin: opts.stdin === undefined ? null : JSON.parse(opts.stdin) });
    if (sc.throwFirst && n === 1) throw new Error("Helfer abgestürzt");
    return sc.helper[args[0]] ?? { type: "error", code: "x", message: "kein Ergebnis" };
  },
  isPackaged: () => false,
  isRunning: () => false,
  env: {},
  openSso: async (launchUrl) => { opened.push(launchUrl); return sc.window; },
});
(async () => {
  const out = [];
  for (const args of sc.seq) {
    try { out.push(await ipc.ssoLogin(...args)); } catch (e) { out.push({ thrown: String(e.message) }); }
  }
  process.stdout.write(JSON.stringify({ out, calls, opened }));
})();
"""

HELPER = {"moodle-sso-start": STARTED, "moodle-sso-finish": FINISHED, "moodle-logout": {"type": "result", "ok": True}}


@unittest.skipUnless(NODE, "node fehlt")
class SsoIpcR39Test(unittest.TestCase):
    def setUp(self) -> None:
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        CONFIG.write_text(json.dumps({**json.loads(saved), "moodle": {"enabled": True}, "courses": []}))

    def node(self, script: str, sc: dict[str, Any]) -> dict[str, Any]:
        r = subprocess.run(["node", "-e", script, str(REPO / "desktop/lib/moodle-ipc.js"), json.dumps(sc)],
                           capture_output=True, text=True, timeout=60, env=os.environ.copy())
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def once(self, window: Any, helper: Any = None, args: Any = None) -> dict[str, Any]:
        return self.node(IPC_NODE, {"args": args or ["http://localhost:8360"], "window": window, "running": False,
                                    "noWindow": False, "helper": helper or HELPER})

    def test_nacheinander_zweimal(self) -> None:
        """Fehler „exclusive gibt die Sperre nie frei“: Nach einer fertigen Anmeldung geht die nächste (z. B. nach
        Abmelden) wieder, statt für immer „Finish the Moodle sign-in that's already open“."""
        res = self.node(SEQ_IPC_NODE, {"seq": [["http://localhost:8360"], ["http://localhost:8360"]],
                                       "window": {"ok": True, "url": REDIRECT}, "helper": HELPER})
        self.assertEqual([o.get("ok") for o in res["out"]], [True, True], res["out"])

    def test_sperre_frei_nach_ausnahme(self) -> None:
        """Fehler „exclusive ohne finally“: Wirft der Helfer-Aufruf (Prozess abgestürzt, Zeitlimit), bleibt die Sperre
        sonst gesetzt und jede weitere Anmeldung bis zum Neustart der App „busy“."""
        res = self.node(SEQ_IPC_NODE, {"seq": [["http://localhost:8360"], ["http://localhost:8360"]], "throwFirst": True,
                                       "window": {"ok": True, "url": REDIRECT}, "helper": HELPER})
        self.assertIn("thrown", res["out"][0])
        self.assertEqual(res["out"][1].get("ok"), True, res["out"])

    def test_fehler_von_sso_start(self) -> None:
        """Fehler „Ergebnis von moodle-sso-start nicht geprüft“: Sagt der Helfer schon beim Start ab (z. B.
        sso_unavailable), kommt dieser Fehler zurück und es öffnet sich kein Fenster mit `undefined`."""
        helper = {**HELPER, "moodle-sso-start": {"type": "error", "code": "sso_unavailable", "message": "Nicht erlaubt."}}
        res = self.once({"ok": True, "url": REDIRECT}, helper)
        self.assertEqual((res["out"]["code"], res["opened"]), ("sso_unavailable", []))
        self.assertEqual([c["args"] for c in res["calls"]], [["moodle-sso-start"]])

    def test_fenster_ohne_adresse(self) -> None:
        """Fehler „Fenster-Ergebnis ohne url akzeptiert“: `{ok: true}` ohne Umleitung führt nicht zu moodle-sso-finish
        (mit redirect undefined)."""
        res = self.once({"ok": True})
        self.assertEqual(res["out"]["code"], "cancelled")
        self.assertEqual([c["args"] for c in res["calls"]], [["moodle-sso-start"]])

    def test_code_des_fensters_bleibt(self) -> None:
        """Fehler „Code des Fensters verloren“: Seite nicht erreichbar oder fremdes App-Schema → dieser Code (und Text)
        statt immer „cancelled“."""
        res = self.once({"ok": False, "code": "sso_unavailable", "message": "Nicht erlaubt."})
        self.assertEqual((res["out"]["code"], res["out"]["message"]), ("sso_unavailable", "Nicht erlaubt."))

    def test_adresse_muss_text_sein(self) -> None:
        """Fehler „ssoLogin prüft die Adresse nicht“: Keine Zeichenkette → invalid, kein Helfer-Aufruf, kein Fenster."""
        res = self.once({"ok": True, "url": REDIRECT}, args=[42])
        self.assertEqual((res["out"]["code"], res["calls"], res["opened"]), ("invalid", [], []))


if __name__ == "__main__":
    unittest.main()

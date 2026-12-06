import tests  # noqa: F401  – zuerst: Datenordner, Schlüsselbund, Netzsperre

"""Stop beendet laufende Moodle-Anfragen sofort, auch bevor der Server antwortet (M3, Prüfer R25, R37).

Vorher wartete ein Stop bei einem Server, der die Anfrage annimmt und nicht antwortet, bis zum Lese-Zeitlimit (30 s):
bei REST-Aufrufen (`core_course_get_contents`, Fristen) und bei Downloads vor dem Antwortkopf. Jetzt meldet jede
Verbindung der Moodle-Sitzung ihren Socket (`client._Sockets`), und ein Stop schließt sie: auf dem Mac aus dem
SIGTERM-Handler (`Run.abort_moodle`), im selben Prozess (iPad) über einen Haken an `SyncControl`.

Die Tests nutzen einen Server auf 127.0.0.1, der Verbindungen annimmt, die Anfrage liest und nie antwortet (mit und
ohne TLS). Ohne die Änderung dauert jeder Test 30 s und scheitert an der Zeitgrenze.
"""

import json
import os
import shutil
import signal
import socket
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from pathlib import Path
from typing import Any, Optional

import requests

from studi_sync.common import AppError
from studi_sync.moodle import client as mclient
from studi_sync.moodle.client import MoodleClient, MoodleToken
from tests.test_golden_ilias import Workspace

TOKEN = "f" * 32  # Platzhalter, kein echtes Token
COURSE = {"id": "mdl-86", "source": "moodle", "kind": "crs", "refId": "86", "title": "Analysis I", "folder": "Analysis",
          "selected": True}


class HangingServer:
    """Nimmt Verbindungen an, liest die Anfrage und antwortet nie (wie ein überlasteter Server). `requests` zählt
    vollständig gelesene Anfragen; Verbindungen ohne Anfrage (Netz-Prüfung vor der Moodle-Phase) zählen nicht."""

    def __init__(self, tls: Optional[ssl.SSLContext] = None) -> None:
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.port = self.sock.getsockname()[1]
        self.tls = tls
        self.requests = 0
        self.got = threading.Event()
        self.open: list[socket.socket] = []
        self.stopped = False
        threading.Thread(target=self._accept, daemon=True).start()

    def _accept(self) -> None:
        while not self.stopped:
            try:
                conn, _ = self.sock.accept()
            except OSError:
                return
            threading.Thread(target=self._hold, args=(conn,), daemon=True).start()

    def _hold(self, conn: socket.socket) -> None:
        try:
            if self.tls is not None:
                conn = self.tls.wrap_socket(conn, server_side=True)
            self.open.append(conn)
            data = b""
            while b"\r\n\r\n" not in data:
                chunk = conn.recv(4096)
                if not chunk:
                    return
                data += chunk
            self.requests += 1
            self.got.set()
            while not self.stopped and conn.recv(4096):  # halten, bis der Client schließt
                pass
        except (OSError, ssl.SSLError):
            return

    def close(self) -> None:
        self.stopped = True
        self.sock.close()
        for c in self.open:
            try:
                c.close()
            except OSError:
                pass


def run_in_thread(fn: Any) -> tuple[threading.Thread, dict[str, Any]]:
    out: dict[str, Any] = {}

    def go() -> None:
        try:
            out["result"] = fn()
        except BaseException as e:  # noqa: BLE001 – im Test auswerten
            out["error"] = e

    t = threading.Thread(target=go, daemon=True)
    t.start()
    return t, out


class SitzungAbbruchTest(unittest.TestCase):
    def server(self, tls: Optional[ssl.SSLContext] = None) -> HangingServer:
        srv = HangingServer(tls)
        self.addCleanup(srv.close)
        return srv

    def test_rest_anfrage_vor_der_antwort(self) -> None:
        """REST-Aufruf (wie core_course_get_contents) hängt, weil der Server nicht antwortet: abort() beendet ihn
        sofort mit `unreachable` (der Aufrufer prüft danach `cancelled()` und meldet den Kurs als abgebrochen)."""
        srv = self.server()
        mc = MoodleClient(f"http://localhost:{srv.port}", MoodleToken(TOKEN))
        self.addCleanup(mc.close)
        t, out = run_in_thread(mc.site_info)
        self.assertTrue(srv.got.wait(10), "Anfrage kam nicht an")
        started = time.monotonic()
        mc.abort()
        t.join(5)
        self.assertFalse(t.is_alive(), "abort() beendete die Anfrage nicht")
        self.assertLess(time.monotonic() - started, 3)
        self.assertIsInstance(out.get("error"), AppError)
        self.assertEqual(out["error"].code, "unreachable")

    def test_tls_vor_der_antwort(self) -> None:
        """Mit TLS (echte Moodle-Seiten): abort() schließt den Socket unter dem TLS-Socket; das blockierte Lesen endet
        sofort mit einem Verbindungsfehler von requests (kein anderer Fehlertyp, kein Warten auf das Zeitlimit)."""
        openssl = shutil.which("openssl")
        if openssl is None:
            self.skipTest("openssl fehlt")
        tmp = Path(tempfile.mkdtemp(prefix="tls-", dir=tests.TEST_ROOT))
        self.addCleanup(shutil.rmtree, tmp, True)
        key, cert = tmp / "key.pem", tmp / "cert.pem"
        subprocess.run([openssl, "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert),
                        "-days", "1", "-subj", "/CN=localhost", "-addext", "subjectAltName=DNS:localhost"],
                       check=True, capture_output=True, timeout=60)
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(str(cert), str(key))
        srv = self.server(ctx)
        session = mclient._session(None)
        self.addCleanup(session.close)
        t, out = run_in_thread(lambda: session.post(f"https://localhost:{srv.port}/webservice/rest/server.php",
                                                    data={"wsfunction": "x"}, timeout=30, verify=str(cert)))
        self.assertTrue(srv.got.wait(10), "Anfrage kam nicht an")
        started = time.monotonic()
        mclient.abort_session(session)
        t.join(5)
        self.assertFalse(t.is_alive(), "abort_session beendete die TLS-Anfrage nicht")
        self.assertLess(time.monotonic() - started, 3)
        self.assertIsInstance(out.get("error"), requests.RequestException, repr(out))

    def test_download_vor_dem_antwortkopf(self) -> None:
        """Download (Datei-Adresse, eigener Thread wie in sync_course): Stop vor dem Antwortkopf → DownloadStopped,
        kein „couldn't download … (unreachable)“ und keine Temp-Datei."""
        from studi_sync.moodle import files

        srv = self.server()
        mc = MoodleClient(f"http://localhost:{srv.port}", MoodleToken(TOKEN))
        self.addCleanup(mc.close)
        folder = Path(tempfile.mkdtemp(prefix="dl-", dir=tests.TEST_ROOT))
        self.addCleanup(shutil.rmtree, folder, True)
        f = files.RemoteFile(cmid=1, modname="resource", section_id=1, section_name="Woche 1", module="Blatt",
                             filepath="/", filename="Blatt.pdf", filesize=10, timemodified=1,
                             fileurl=f"http://localhost:{srv.port}/webservice/pluginfile.php/1/mod_resource/content/0/Blatt.pdf")
        stop = threading.Event()
        t, out = run_in_thread(lambda: files.download(mc, f, folder, should_stop=stop.is_set))
        self.assertTrue(srv.got.wait(10), "Anfrage kam nicht an")
        started = time.monotonic()
        stop.set()
        mc.abort()
        t.join(5)
        self.assertFalse(t.is_alive())
        self.assertLess(time.monotonic() - started, 3)
        self.assertIsInstance(out.get("error"), files.DownloadStopped, repr(out))
        self.assertEqual([p.name for p in folder.iterdir()], [])

    def test_ueber_einen_http_proxy(self) -> None:
        """Über einen HTTP-Proxy (Umgebung oder Systemeinstellung, wie requests ihn wählt): die Verbindung zum Proxy
        meldet ihren Socket ebenso (`proxy_manager_for`), Stop beendet die hängende Anfrage."""
        srv = self.server()
        session = mclient._session(None)
        self.addCleanup(session.close)
        proxy = f"http://127.0.0.1:{srv.port}"
        t, out = run_in_thread(lambda: session.post("http://moodle.example.org/webservice/rest/server.php", data={"a": 1},
                                                    timeout=30, proxies={"http": proxy}))
        self.assertTrue(srv.got.wait(10), "Anfrage kam beim Proxy nicht an")
        started = time.monotonic()
        mclient.abort_session(session)
        t.join(5)
        self.assertFalse(t.is_alive(), "abort_session beendete die Anfrage über den Proxy nicht")
        self.assertLess(time.monotonic() - started, 3)
        self.assertIsInstance(out.get("error"), requests.RequestException, repr(out))

    def hangs_then_aborted(self, srv: HangingServer, session: Any, request: Any, abort_first: bool = False) -> Any:
        if abort_first:
            mclient.abort_session(session)
        t, out = run_in_thread(request)
        if not abort_first:
            self.assertTrue(srv.got.wait(10), "Anfrage kam nicht an")
            mclient.abort_session(session)
        started = time.monotonic()
        t.join(5)
        self.assertFalse(t.is_alive(), "Stop beendete die Anfrage nicht")
        self.assertLess(time.monotonic() - started, 3)
        self.assertIsInstance(out.get("error"), requests.RequestException, repr(out))
        return out

    def test_neue_verbindung_nach_dem_stop(self) -> None:
        """Prüfer R37: Stop zwischen zwei Anfragen (z. B. nach core_course_get_contents, vor mod_assign_get_assignments,
        oder ein zweiter Download-Thread) – die danach aufgebaute Verbindung wird sofort geschlossen, statt bis zum
        Zeitlimit auf einen hängenden Server zu warten."""
        srv = self.server()
        session = mclient._session(None)
        self.addCleanup(session.close)
        self.hangs_then_aborted(srv, session, lambda: session.post(f"http://localhost:{srv.port}/x", timeout=30),
                                abort_first=True)

    def test_https_ueber_proxy_connect_haengt(self) -> None:
        """Prüfer R37: https über einen HTTP-Proxy (echte Moodle-Seiten hinter einem Proxy) ist ein CONNECT-Tunnel. Nimmt
        der Proxy CONNECT an und antwortet nie, beendet Stop das Warten (der TCP-Socket ist schon beim Aufbau gemeldet)."""
        srv = self.server()
        session = mclient._session(None)
        self.addCleanup(session.close)
        self.hangs_then_aborted(srv, session, lambda: session.post(
            "https://moodle.example.org/webservice/rest/server.php", data={"a": 1}, timeout=30,
            proxies={"https": f"http://127.0.0.1:{srv.port}"}))

    def test_ohne_eigene_sitzung_nichts_zu_tun(self) -> None:
        """Sitzungen von außen (Tests mit nachgebauter Sitzung) haben keine Socket-Liste: abort() tut nichts."""
        class Fake:
            def close(self) -> None:
                pass

        mc = MoodleClient("http://localhost:1", MoodleToken(TOKEN), session=Fake())  # type: ignore[arg-type]
        mc.abort()
        mclient.abort_session(None)

    def test_liste_raeumt_geschlossene_auf(self) -> None:
        reg = mclient._Sockets()
        socks = [socket.socket() for _ in range(3)]
        for s in socks:
            reg.add(s)
        socks[0].close()
        reg.add(socket.socket())
        self.assertEqual(len(reg._socks), 3)
        reg.abort()  # nicht verbundene Sockets: kein Fehler
        for s in reg._socks + socks:
            s.close()


class LaufAbbruchTest(unittest.TestCase):
    """Stop mitten in einer hängenden Moodle-Anfrage im ganzen Lauf: Mac (SIGTERM an den Helfer) und iPad
    (SyncControl im selben Prozess). Ohne die Änderung endet der Lauf erst nach 30 s."""

    def config(self, port: int) -> dict[str, Any]:
        return {"courses": [COURSE],
                "moodle": {"enabled": True, "url": f"http://localhost:{port}", "username": "student1", "login": "password"}}

    def test_mac_sigterm(self) -> None:
        srv = HangingServer()
        self.addCleanup(srv.close)
        ws = Workspace("abbruch-r37-mac")
        for c in ws.config["courses"]:
            c["selected"] = False
        ws.config["courses"].append(COURSE)
        ws.config["moodle"] = self.config(srv.port)["moodle"]
        ws.save_config()
        secret = ws.root / "moodle-secret.json"
        secret.write_text(json.dumps({"token": TOKEN}))
        proc = ws.start(GOLDEN_MOODLE_SECRET_FILE=str(secret))
        self.addCleanup(lambda: proc.poll() is None and proc.kill())
        self.assertTrue(srv.got.wait(30), "keine Moodle-Anfrage")
        time.sleep(0.3)
        pid = ws.state().get("pid")
        self.assertIsInstance(pid, int, ws.state())
        started = time.monotonic()
        os.kill(pid, signal.SIGTERM)
        out, err = proc.communicate(timeout=60)
        self.assertLess(time.monotonic() - started, 5, "Stop wartete auf das Zeitlimit")
        snap = ws.snapshot(proc.returncode, out, err)
        self.assertNotIn("stderr", snap)
        run = snap["runs"][0]
        self.assertEqual((run["status"], run["courses"]["mdl-86"]["status"]), ("cancelled", "cancelled"))
        self.assertEqual(run["courses"]["mdl-86"]["problems"], [])

    def test_ipad_synccontrol(self) -> None:
        from studi_sync import sync
        from studi_sync.common import CONFIG, RUNS, STATE
        from studi_sync.moodle import credentials

        srv = HangingServer()
        self.addCleanup(srv.close)
        saved = CONFIG.read_bytes()
        self.addCleanup(CONFIG.write_bytes, saved)
        for f in (RUNS, STATE):
            self.addCleanup(f.unlink, missing_ok=True)
        cfg = {k: v for k, v in json.loads(saved).items() if k != "username"}
        cfg.update(targetDir=str(tests.TEST_ROOT / "abbruch-r37-ipad" / "Uni"), **self.config(srv.port))
        CONFIG.write_text(json.dumps(cfg))
        url = f"http://localhost:{srv.port}"
        credentials.save(url, "student1", MoodleToken(TOKEN))
        self.addCleanup(credentials.delete, url, "student1")
        control = sync.SyncControl()
        t, out = run_in_thread(lambda: sync.sync(False, control))
        self.assertTrue(srv.got.wait(30), "keine Moodle-Anfrage")
        started = time.monotonic()
        control.cancel()
        t.join(10)
        self.assertFalse(t.is_alive(), "Stop wartete auf das Zeitlimit")
        self.assertLess(time.monotonic() - started, 5)
        record = out.get("result")
        self.assertIsNotNone(record, repr(out))
        self.assertEqual((record["status"], record["courses"]["mdl-86"]["status"]), ("cancelled", "cancelled"))


if __name__ == "__main__":
    unittest.main()
